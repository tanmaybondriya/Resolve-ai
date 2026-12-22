from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.incidents.models import Incident, IncidentSeverity, IncidentStatus
from app.modules.incidents.schemas import IncidentCreate, IncidentResponse, IncidentUpdate
from app.modules.users.models import User, UserRole


router = APIRouter(prefix="/incidents", tags=["Incidents"])
IncidentReader = Annotated[
    User, Depends(require_roles(UserRole.ADMIN, UserRole.ENGINEER, UserRole.INCIDENT_MANAGER))
]
IncidentWriter = Annotated[
    User, Depends(require_roles(UserRole.ENGINEER, UserRole.INCIDENT_MANAGER))
]


def accessible_incidents(user: User) -> Select[tuple[Incident]]:
    query = select(Incident)
    if user.role == UserRole.ENGINEER:
        query = query.where(Incident.assigned_to_id == user.id)
    return query


def validate_assignee(db: Session, user_id: UUID) -> None:
    engineer = db.scalar(
        select(User)
        .where(User.id == user_id, User.role == UserRole.ENGINEER, User.is_active.is_(True))
        .with_for_update()
    )
    if engineer is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Assignee must be an active engineer",
        )


@router.post("", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
def create_incident(
    data: IncidentCreate,
    response: Response,
    user: IncidentWriter,
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    assigned_to_id = data.assigned_to_id
    if user.role == UserRole.ENGINEER:
        if assigned_to_id is not None and assigned_to_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Engineers can only assign new incidents to themselves",
            )
        assigned_to_id = user.id
    elif assigned_to_id is not None:
        validate_assignee(db, assigned_to_id)

    incident = Incident(
        title=data.title,
        description=data.description,
        service=data.service,
        severity=data.severity,
        created_by_id=user.id,
        assigned_to_id=assigned_to_id,
    )
    db.add(incident)
    db.flush()
    result = IncidentResponse.model_validate(incident)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("", response_model=list[IncidentResponse])
def list_incidents(
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
    incident_status: Annotated[IncidentStatus | None, Query(alias="status")] = None,
    severity: IncidentSeverity | None = None,
    service: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    assigned_to_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[IncidentResponse]:
    query = accessible_incidents(user)
    if incident_status is not None:
        query = query.where(Incident.status == incident_status)
    if severity is not None:
        query = query.where(Incident.severity == severity)
    if service is not None:
        query = query.where(Incident.service == service)
    if assigned_to_id is not None:
        query = query.where(Incident.assigned_to_id == assigned_to_id)

    incidents = db.scalars(
        query.order_by(Incident.created_at.desc(), Incident.id.desc()).offset(offset).limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return [IncidentResponse.model_validate(incident) for incident in incidents]


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: UUID,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    incident = db.scalar(accessible_incidents(user).where(Incident.id == incident_id))
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    response.headers["Cache-Control"] = "no-store"
    return IncidentResponse.model_validate(incident)


@router.patch("/{incident_id}", response_model=IncidentResponse)
def update_incident(
    incident_id: UUID,
    data: IncidentUpdate,
    response: Response,
    user: IncidentWriter,
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    incident = db.scalar(
        accessible_incidents(user).where(Incident.id == incident_id).with_for_update()
    )
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    changes = data.model_dump(exclude_unset=True)
    if "assigned_to_id" in changes:
        if user.role != UserRole.INCIDENT_MANAGER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only incident managers can change assignments",
            )
        if data.assigned_to_id is not None:
            validate_assignee(db, data.assigned_to_id)

    for field, value in changes.items():
        setattr(incident, field, value)

    db.flush()
    result = IncidentResponse.model_validate(incident)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result
