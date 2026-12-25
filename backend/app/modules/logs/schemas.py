from datetime import datetime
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
