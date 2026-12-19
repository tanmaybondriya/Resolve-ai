from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.auth.schemas import UserResponse
from app.modules.users.models import User, UserRole
from app.modules.users.schemas import RoleUpdateRequest


router = APIRouter(prefix="/users", tags=["Users"])
admin_required = require_roles(UserRole.ADMIN)


@router.get(
    "", response_model=list[UserResponse], dependencies=[Depends(admin_required)]
)
def list_users(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[UserResponse]:
    users = db.scalars(
        select(User).order_by(User.created_at, User.id).offset(offset).limit(limit)
    ).all()
    response.headers["Cache-Control"] = "no-store"
    return [UserResponse.model_validate(user) for user in users]


@router.patch("/{user_id}/role", response_model=UserResponse)
def update_user_role(
    user_id: UUID,
    data: RoleUpdateRequest,
    response: Response,
    admin: Annotated[User, Depends(admin_required)],
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    if admin.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Cannot change your own role"
        )

    # Lock both users in a consistent order and recheck the acting admin's role.
    users = db.scalars(
        select(User)
        .where(User.id.in_([admin.id, user_id]))
        .order_by(User.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    users_by_id = {user.id: user for user in users}
    acting_admin = users_by_id.get(admin.id)
    if acting_admin is None or not acting_admin.is_active or acting_admin.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions"
        )

    user = users_by_id.get(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.role = data.role
    db.flush()
    result = UserResponse.model_validate(user)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result
