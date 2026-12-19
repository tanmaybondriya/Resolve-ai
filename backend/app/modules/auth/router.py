from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Response, status
from psycopg.errors import UniqueViolation
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.core.tokens import (
    ACCESS_TOKEN_LIFETIME,
    REFRESH_SESSION_LIFETIME,
    TokenClaims,
    create_token,
    decode_token,
)
from app.database.session import get_db
from app.modules.auth.dependencies import get_access_claims, get_current_user, invalid_token
from app.modules.auth.models import AuthSession
from app.modules.auth.schemas import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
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


def issue_tokens(auth_session: AuthSession, now: datetime) -> TokenResponse:
    auth_session.refresh_token_id = uuid4()
    access_expiry = min(now + ACCESS_TOKEN_LIFETIME, auth_session.expires_at)

    access_token = create_token(
        TokenClaims(auth_session.user_id, auth_session.id, uuid4()),
        "access",
        now,
        access_expiry,
    )
    refresh_token = create_token(
        TokenClaims(auth_session.user_id, auth_session.id, auth_session.refresh_token_id),
        "refresh",
        now,
        auth_session.expires_at,
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=int((access_expiry - now).total_seconds()),
    )


@router.post("/login", response_model=TokenResponse)
def login_user(
    data: LoginRequest, response: Response, db: Annotated[Session, Depends(get_db)]
) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == data.email))
    password_valid = verify_password(
        data.password.get_secret_value(), user.password_hash if user else None
    )
    if not password_valid or user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    now = datetime.now(UTC).replace(microsecond=0)
    auth_session = AuthSession(
        id=uuid4(), user_id=user.id, expires_at=now + REFRESH_SESSION_LIFETIME
    )
    tokens = issue_tokens(auth_session, now)
    db.add(auth_session)
    db.commit()

    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return tokens


@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(
    data: RefreshRequest, response: Response, db: Annotated[Session, Depends(get_db)]
) -> TokenResponse:
    try:
        claims = decode_token(data.refresh_token.get_secret_value(), "refresh")
    except jwt.InvalidTokenError as exc:
        raise invalid_token() from exc

    # Lock the session until the replacement token ID is committed.
    auth_session = db.scalar(
        select(AuthSession)
        .where(AuthSession.id == claims.session_id, AuthSession.user_id == claims.user_id)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if (
        auth_session is None
        or auth_session.revoked_at is not None
        or auth_session.expires_at <= now
    ):
        raise invalid_token()

    if auth_session.refresh_token_id != claims.token_id:
        # A previously rotated token was reused, so revoke this session.
        auth_session.revoked_at = now
        db.commit()
        raise invalid_token()

    user = db.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise invalid_token()

    tokens = issue_tokens(auth_session, now.replace(microsecond=0))
    db.commit()

    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return tokens


@router.get("/me", response_model=UserResponse)
def read_current_user(
    response: Response, user: Annotated[User, Depends(get_current_user)]
) -> UserResponse:
    response.headers["Cache-Control"] = "no-store"
    return UserResponse.model_validate(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_user(
    claims: Annotated[TokenClaims, Depends(get_access_claims)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.id == claims.session_id,
            AuthSession.user_id == claims.user_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
