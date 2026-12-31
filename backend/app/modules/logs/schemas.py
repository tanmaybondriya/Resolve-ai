from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.modules.logs.features import LogWindow
from app.modules.logs.models import LogFormat


class LogUploadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    uploaded_by_id: UUID
    filename: str
    format: LogFormat
    size_bytes: int
    sha256: str
    created_at: datetime


class LogEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    sequence: int
    timestamp: datetime | None
    severity: str
    message: str


class LogProcessingResponse(BaseModel):
    upload_id: UUID
    entry_count: int


class LogFeaturesResponse(BaseModel):
    upload_id: UUID
    total_entries: int
    missing_timestamp_count: int
    window_seconds: int = 60
    windows: list[LogWindow]
    has_more: bool


Trigger = Literal["isolation_forest", "high_volume", "low_volume"]


class AnomalyWindow(BaseModel):
    window_start: datetime
    total_count: int
    forest_score: float
    volume_deviation: float
    score_ratio: float
    flagged: bool
    triggers: list[Trigger]


class AnomalyPage(BaseModel):
    incident_id: UUID
    upload_id: UUID
    missing_timestamp_count: int
    window_seconds: int
    flagged_on_page: int
    windows: list[AnomalyWindow]
    has_more: bool


class AnomalyEvent(BaseModel):
    start: datetime
    end_exclusive: datetime
    duration_minutes: int
    total_count: int
    peak_minute: datetime
    peak_score_ratio: float
    triggers: list[Trigger]


class AnomalyEventPage(BaseModel):
    incident_id: UUID
    upload_id: UUID
    missing_timestamp_count: int
    events: list[AnomalyEvent]
    has_more: bool


class EventEvidencePage(BaseModel):
    incident_id: UUID
    upload_id: UUID
    event: AnomalyEvent
    severity_counts: dict[str, int]
    entries: list[LogEntryResponse]
    has_more: bool
