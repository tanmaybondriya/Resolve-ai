from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC
from functools import lru_cache, partial
from hashlib import sha256
from itertools import batched, dropwhile, islice
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from pydantic import AwareDatetime
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.incidents.models import Incident
from app.modules.incidents.router import IncidentReader, IncidentWriter, accessible_incidents
from app.modules.logs.events import group_events
from app.modules.logs.features import LogWindow, build_windows
from app.modules.logs.models import LogEntry, LogUpload, MAX_LOG_BYTES
from app.modules.logs.processing import parse_entries
from app.modules.logs.schemas import (
    AnomalyEvent, AnomalyEventPage, AnomalyPage, AnomalyWindow, EventEvidencePage,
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


def processed_counts(db: Session, user: User, incident_id: UUID, upload_id: UUID) -> tuple[int, int]:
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

    return total, total - timestamped


def timestamped_entries(upload_id: UUID):
    return (
        select(LogEntry.timestamp, LogEntry.severity)
        .where(LogEntry.upload_id == upload_id, LogEntry.timestamp.is_not(None))
        .order_by(LogEntry.timestamp, LogEntry.sequence)
        .execution_options(yield_per=1000)
    )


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
    total, missing = processed_counts(db, user, incident_id, upload_id)
    with db.execute(timestamped_entries(upload_id)) as rows:
        windows = list(islice(build_windows(rows.tuples()), offset, offset + limit + 1))

    response.headers["Cache-Control"] = "no-store"
    return LogFeaturesResponse(
        upload_id=upload_id,
        total_entries=total,
        missing_timestamp_count=missing,
        windows=windows[:limit],
        has_more=len(windows) > limit,
    )


@lru_cache(maxsize=1)
def get_scorer() -> Callable[[list[LogWindow]], list[dict]]:
    # Load on first use so the rest of the API can run without ML dependencies.
    try:
        from app.modules.logs.detector import load_detector, score_rows

        return partial(score_rows, detector=load_detector())
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Anomaly detector unavailable. Check the ML installation and saved model.",
        ) from exc


@router.get(
    "/{upload_id}/anomalies",
    response_model=AnomalyPage,
    responses={
        404: {"description": "Upload unavailable for this incident or user"},
        409: {"description": "Upload needs processing"},
        503: {"description": "Detector unavailable"},
    },
)
def get_anomalies(
    incident_id: UUID,
    response: Response,
    features: Annotated[LogFeaturesResponse, Depends(get_log_features)],
) -> AnomalyPage:
    """Score a page of observed minutes. Ratios above one exceed a calibrated cutoff."""
    if features.total_entries == features.missing_timestamp_count:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No timestamped windows to score. Check the log timestamps.",
        )

    scorer = get_scorer()
    results = scorer(features.windows)
    response.headers["Cache-Control"] = "no-store"
    return AnomalyPage(
        incident_id=incident_id,
        upload_id=features.upload_id,
        missing_timestamp_count=features.missing_timestamp_count,
        window_seconds=features.window_seconds,
        flagged_on_page=sum(row["flagged"] for row in results),
        windows=results,
        has_more=features.has_more,
    )


def iter_anomaly_events(db: Session, upload_id: UUID) -> Iterator[AnomalyEvent]:
    scorer = get_scorer()
    with db.execute(timestamped_entries(upload_id)) as rows:
        scored = (
            AnomalyWindow.model_validate(row)
            for batch in batched(build_windows(rows.tuples()), 500)
            for row in scorer(list(batch))
        )
        yield from group_events(scored)


def count_missing_for_events(db: Session, user: User, incident_id: UUID, upload_id: UUID) -> int:
    total, missing = processed_counts(db, user, incident_id, upload_id)
    if total == missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="No timestamped windows to score. Check the log timestamps.",
        )
    return missing


@router.get("/{upload_id}/anomalies/events", response_model=AnomalyEventPage)
def list_anomaly_events(
    incident_id: UUID,
    upload_id: UUID,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> AnomalyEventPage:
    """Return whole events in chronological order. Missing or normal minutes break a run."""
    missing = count_missing_for_events(db, user, incident_id, upload_id)
    with closing(iter_anomaly_events(db, upload_id)) as stream:
        events = list(islice(stream, offset, offset + limit + 1))

    response.headers["Cache-Control"] = "no-store"
    return AnomalyEventPage(
        incident_id=incident_id,
        upload_id=upload_id,
        missing_timestamp_count=missing,
        events=events[:limit],
        has_more=len(events) > limit,
    )


@router.get("/{upload_id}/anomalies/events/evidence", response_model=EventEvidencePage)
def get_event_evidence(
    incident_id: UUID,
    upload_id: UUID,
    event_start: AwareDatetime,
    response: Response,
    user: IncidentReader,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
) -> EventEvidencePage:
    """Use the exact start from the events response to retrieve normalized log evidence."""
    count_missing_for_events(db, user, incident_id, upload_id)
    start = event_start.astimezone(UTC)
    with closing(iter_anomaly_events(db, upload_id)) as stream:
        event = next(dropwhile(lambda item: item.start < start, stream), None)
    if event is None or event.start != start:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")

    bounds = (
        LogEntry.upload_id == upload_id,
        LogEntry.timestamp >= event.start,
        LogEntry.timestamp < event.end_exclusive,
    )
    counts = db.execute(
        select(LogEntry.severity, func.count()).where(*bounds).group_by(LogEntry.severity)
    ).all()
    entries = db.scalars(
        select(LogEntry).where(*bounds)
        .order_by(LogEntry.timestamp, LogEntry.sequence).offset(offset).limit(limit + 1)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return EventEvidencePage(
        incident_id=incident_id,
        upload_id=upload_id,
        event=event,
        severity_counts={severity: count for severity, count in counts},
        entries=[LogEntryResponse.model_validate(entry) for entry in entries[:limit]],
        has_more=len(entries) > limit,
    )
