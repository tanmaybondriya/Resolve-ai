from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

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
