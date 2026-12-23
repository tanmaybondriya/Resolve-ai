from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.incidents.lifecycle import ALLOWED_TRANSITIONS
from app.modules.incidents.models import Incident, IncidentSeverity, IncidentStatus, IncidentTransition
from app.modules.incidents.schemas import (
    IncidentCreate,
    IncidentResponse,
    IncidentTransitionRequest,
    IncidentTransitionResponse,
    IncidentUpdate,
)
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


@router.post("/{incident_id}/transitions", response_model=IncidentResponse)
def transition_incident(
    incident_id: UUID,
    data: IncidentTransitionRequest,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
) -> IncidentResponse:
    incident = db.scalar(
        accessible_incidents(user).where(Incident.id == incident_id).with_for_update()
    )
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    if incident.status != data.expected_status:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Incident status has changed")

    allowed_roles = ALLOWED_TRANSITIONS.get((incident.status, data.status))
    if allowed_roles is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invalid lifecycle transition")
    if user.role not in allowed_roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")

    now = datetime.now(UTC)
    db.add(
        IncidentTransition(
            incident_id=incident.id,
            actor_id=user.id,
            actor_role=user.role,
            from_status=incident.status,
            to_status=data.status,
            note=data.note,
            recovery_verified=data.recovery_verified,
            created_at=now,
        )
    )
    incident.status = data.status
    incident.updated_at = now
    if data.status == IncidentStatus.RESOLVED:
        incident.resolved_at = now
    elif data.status == IncidentStatus.CLOSED:
        incident.closed_at = now
    elif data.status == IncidentStatus.OPEN:
        incident.resolved_at = None
        incident.closed_at = None

    db.flush()
    result = IncidentResponse.model_validate(incident)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/{incident_id}/transitions", response_model=list[IncidentTransitionResponse])
def list_incident_transitions(
    incident_id: UUID,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[IncidentTransitionResponse]:
    incident = db.scalar(accessible_incidents(user).where(Incident.id == incident_id))
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    transitions = db.scalars(
        select(IncidentTransition)
        .where(IncidentTransition.incident_id == incident_id)
        .order_by(IncidentTransition.created_at, IncidentTransition.id)
        .offset(offset)
        .limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return [IncidentTransitionResponse.model_validate(transition) for transition in transitions]
