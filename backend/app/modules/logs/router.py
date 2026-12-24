from hashlib import sha256
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.incidents.models import Incident
from app.modules.incidents.router import IncidentReader, IncidentWriter, accessible_incidents
from app.modules.logs.models import LogUpload, MAX_LOG_BYTES
from app.modules.logs.schemas import LogUploadResponse
from app.modules.logs.validation import validate_upload


router = APIRouter(prefix="/incidents/{incident_id}/logs", tags=["Incident logs"])


@router.post(
    "", response_model=LogUploadResponse, status_code=status.HTTP_201_CREATED,
    max_body_size=MAX_LOG_BYTES + 64 * 1024,
    responses={200: {"model": LogUploadResponse, "description": "Identical log already uploaded"}},
)
def upload_log(
    incident_id: UUID,
    file: Annotated[UploadFile, File(description="UTF-8 log file up to 10 MiB")],
    response: Response,
    user: IncidentWriter,
    db: Annotated[Session, Depends(get_db)],
) -> LogUploadResponse:
    incident = db.scalar(accessible_incidents(user).where(Incident.id == incident_id))
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    filename, log_format, content = validate_upload(file)
    digest = sha256(content).hexdigest()

    # Recheck assignment under the incident lock before persisting or returning a duplicate.
    incident = db.scalar(
        accessible_incidents(user).where(Incident.id == incident_id).with_for_update()
    )
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    upload = db.scalar(
        select(LogUpload).where(
            LogUpload.incident_id == incident_id,
            LogUpload.format == log_format,
            LogUpload.sha256 == digest,
        )
    )
    if upload is None:
        upload = LogUpload(
            incident_id=incident_id,
            uploaded_by_id=user.id,
            filename=filename,
            format=log_format,
            size_bytes=len(content),
            sha256=digest,
            content=content,
        )
        db.add(upload)
        db.flush()
    else:
        response.status_code = status.HTTP_200_OK

    result = LogUploadResponse.model_validate(upload)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("", response_model=list[LogUploadResponse])
def list_logs(
    incident_id: UUID,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[LogUploadResponse]:
    incident = db.scalar(accessible_incidents(user).where(Incident.id == incident_id))
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")

    uploads = db.scalars(
        select(LogUpload).where(LogUpload.incident_id == incident_id)
        .order_by(LogUpload.created_at.desc(), LogUpload.id.desc())
        .offset(offset).limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return [LogUploadResponse.model_validate(upload) for upload in uploads]
