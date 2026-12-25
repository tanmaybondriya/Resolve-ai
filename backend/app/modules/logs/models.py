from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint, DateTime, Enum, ForeignKey, Integer, LargeBinary,
    String, Text, UniqueConstraint, Uuid, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


MAX_LOG_BYTES = 10 * 1024 * 1024


class LogFormat(StrEnum):
    TEXT = "text"
    JSON = "json"
    JSONL = "jsonl"


class LogUpload(Base):
    __tablename__ = "log_uploads"
    __table_args__ = (
        UniqueConstraint("incident_id", "format", "sha256", name="uq_log_uploads_content"),
        CheckConstraint(
            f"size_bytes BETWEEN 1 AND {MAX_LOG_BYTES}", name="ck_log_uploads_size"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("incidents.id", ondelete="RESTRICT"), index=True
    )
    uploaded_by_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT")
    )
    filename: Mapped[str] = mapped_column(String(255))
    format: Mapped[LogFormat] = mapped_column(
        Enum(
            LogFormat,
            values_callable=lambda formats: [item.value for item in formats],
            native_enum=False,
            create_constraint=True,
            name="ck_log_uploads_format",
        )
    )
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class LogEntry(Base):
    __tablename__ = "log_entries"

    upload_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("log_uploads.id", ondelete="CASCADE"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    severity: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(Text)
