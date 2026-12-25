from hashlib import sha256
from itertools import batched, islice
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.incidents.models import Incident
from app.modules.incidents.router import IncidentReader, IncidentWriter, accessible_incidents
from app.modules.logs.features import build_windows
from app.modules.logs.models import LogEntry, LogUpload, MAX_LOG_BYTES
from app.modules.logs.processing import parse_entries
from app.modules.logs.schemas import (
    LogEntryResponse, LogFeaturesResponse, LogProcessingResponse, LogUploadResponse,
)
from app.modules.users.models import User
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


def find_upload(
    db: Session, user: User, incident_id: UUID, upload_id: UUID, *, lock: bool = False
) -> LogUpload:
    query = select(LogUpload).where(
        LogUpload.id == upload_id,
        LogUpload.incident_id == incident_id,
        LogUpload.incident_id.in_(accessible_incidents(user).with_only_columns(Incident.id)),
    )
    if lock:
        query = query.with_for_update()
    upload = db.scalar(query)
    if upload is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Log upload not found")
    return upload


@router.post("/{upload_id}/process", response_model=LogProcessingResponse)
def process_log(
    incident_id: UUID,
    upload_id: UUID,
    response: Response,
    user: IncidentWriter,
    db: Annotated[Session, Depends(get_db)],
) -> LogProcessingResponse:
    upload = find_upload(db, user, incident_id, upload_id, lock=True)
    count = db.scalar(
        select(func.count()).select_from(LogEntry).where(LogEntry.upload_id == upload_id)
    )
    if not count:
        # Commit all batches together so a failed attempt can be retried safely.
        count = 0
        for batch in batched(parse_entries(upload.content, upload.format), 500):
            rows = [dict(entry, upload_id=upload_id) for entry in batch]
            db.execute(insert(LogEntry), rows)
            count += len(rows)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return LogProcessingResponse(upload_id=upload_id, entry_count=count)


@router.get("/{upload_id}/entries", response_model=list[LogEntryResponse])
def list_entries(
    incident_id: UUID,
    upload_id: UUID,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[LogEntryResponse]:
    find_upload(db, user, incident_id, upload_id)
    entries = db.scalars(
        select(LogEntry).where(LogEntry.upload_id == upload_id)
        .order_by(LogEntry.sequence).offset(offset).limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return [LogEntryResponse.model_validate(entry) for entry in entries]


@router.get("/{upload_id}/features", response_model=LogFeaturesResponse)
def get_log_features(
    incident_id: UUID,
    upload_id: UUID,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> LogFeaturesResponse:
    """Return observed UTC minutes. Error rate includes ERROR and CRITICAL entries."""
    find_upload(db, user, incident_id, upload_id)
    total, timestamped = db.execute(
        select(func.count(), func.count(LogEntry.timestamp))
        .select_from(LogEntry)
        .where(LogEntry.upload_id == upload_id)
    ).one()
    if total == 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Process the log upload first"
        )

    query = (
        select(LogEntry.timestamp, LogEntry.severity)
        .where(LogEntry.upload_id == upload_id, LogEntry.timestamp.is_not(None))
        .order_by(LogEntry.timestamp, LogEntry.sequence)
        .execution_options(yield_per=1000)
    )
    with db.execute(query) as rows:
        windows = list(islice(build_windows(rows.tuples()), offset, offset + limit + 1))

    response.headers["Cache-Control"] = "no-store"
    return LogFeaturesResponse(
        upload_id=upload_id,
        total_entries=total,
        missing_timestamp_count=total - timestamped,
        windows=windows[:limit],
        has_more=len(windows) > limit,
    )
