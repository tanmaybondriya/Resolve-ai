from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints, model_validator

from app.modules.incidents.models import IncidentSeverity, IncidentStatus
from app.modules.users.models import UserRole


Title = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
]
Service = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class IncidentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Description
    service: Service
    severity: IncidentSeverity
    assigned_to_id: UUID | None = None


class IncidentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    description: Description | None = None
    service: Service | None = None
    severity: IncidentSeverity | None = None
    assigned_to_id: UUID | None = None

    @model_validator(mode="after")
    def validate_update(self) -> "IncidentUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        for field in self.model_fields_set - {"assigned_to_id"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str
    service: str
    severity: IncidentSeverity
    status: IncidentStatus
    created_by_id: UUID
    assigned_to_id: UUID | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None


class IncidentTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_status: IncidentStatus
    status: IncidentStatus
    note: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    recovery_verified: StrictBool = False

    @model_validator(mode="after")
    def validate_recovery(self) -> "IncidentTransitionRequest":
        if self.status == IncidentStatus.RESOLVED and not self.recovery_verified:
            raise ValueError("Resolution requires verified recovery and a verification note")
        if self.status != IncidentStatus.RESOLVED and self.recovery_verified:
            raise ValueError("Recovery verification applies only to resolution")
        return self


class IncidentTransitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    actor_id: UUID
    actor_role: UserRole
    from_status: IncidentStatus
    to_status: IncidentStatus
    note: str
    recovery_verified: bool
    created_at: datetime
