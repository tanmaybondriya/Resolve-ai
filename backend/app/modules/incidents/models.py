from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Enum, ForeignKey, String, Text, Uuid, false, func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.modules.users.models import UserRole


class IncidentSeverity(StrEnum):
    SEV_1 = "SEV-1"
    SEV_2 = "SEV-2"
    SEV_3 = "SEV-3"
    SEV_4 = "SEV-4"


class IncidentStatus(StrEnum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    INVESTIGATION_FAILED = "INVESTIGATION_FAILED"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    service: Mapped[str] = mapped_column(String(100))
    severity: Mapped[IncidentSeverity] = mapped_column(
        Enum(
            IncidentSeverity,
            values_callable=lambda severities: [severity.value for severity in severities],
            native_enum=False,
            create_constraint=True,
            name="ck_incidents_severity",
        )
    )
    status: Mapped[IncidentStatus] = mapped_column(
        Enum(
            IncidentStatus,
            native_enum=False,
            create_constraint=True,
            name="ck_incidents_status",
        ),
        server_default=IncidentStatus.OPEN.value,
        index=True,
    )
    created_by_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    assigned_to_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IncidentTransition(Base):
    __tablename__ = "incident_transitions"
    __table_args__ = (
        CheckConstraint(
            "recovery_verified = (to_status = 'RESOLVED')",
            name="ck_incident_transitions_recovery_verified",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("incidents.id", ondelete="RESTRICT"), index=True
    )
    actor_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT")
    )
    actor_role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            values_callable=lambda roles: [role.value for role in roles],
            native_enum=False,
            create_constraint=True,
            name="ck_incident_transitions_actor_role",
        )
    )
    from_status: Mapped[IncidentStatus] = mapped_column(
        Enum(
            IncidentStatus, native_enum=False, create_constraint=True,
            name="ck_incident_transitions_from_status",
        )
    )
    to_status: Mapped[IncidentStatus] = mapped_column(
        Enum(
            IncidentStatus, native_enum=False, create_constraint=True,
            name="ck_incident_transitions_to_status",
        )
    )
    note: Mapped[str] = mapped_column(Text)
    recovery_verified: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
