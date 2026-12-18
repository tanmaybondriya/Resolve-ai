from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.database.session import get_db
from app.modules.auth.schemas import RegisterRequest, UserResponse
from app.modules.users.models import User, UserRole


router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Email already registered"}},
)
def register_user(
    data: RegisterRequest, db: Annotated[Session, Depends(get_db)]
) -> UserResponse:
    user = User(
        full_name=data.full_name,
        email=data.email,
        password_hash=hash_password(data.password.get_secret_value()),
        role=UserRole.ENGINEER,
    )
    db.add(user)

    try:
        db.flush()
        response = UserResponse.model_validate(user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if (
            isinstance(exc.orig, UniqueViolation)
            and exc.orig.diag.constraint_name == "uq_users_email"
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
            ) from exc
        raise

    return response
