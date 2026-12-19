from pydantic import BaseModel, ConfigDict

from app.modules.users.models import UserRole


class RoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: UserRole
