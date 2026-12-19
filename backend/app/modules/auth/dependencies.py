from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.tokens import TokenClaims, decode_token
from app.database.session import get_db
from app.modules.auth.models import AuthSession
from app.modules.users.models import User, UserRole


bearer_scheme = HTTPBearer(auto_error=False)


def invalid_token() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_access_claims(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> TokenClaims:
    if credentials is None:
        raise invalid_token()

    try:
        return decode_token(credentials.credentials, "access")
    except jwt.InvalidTokenError as exc:
        raise invalid_token() from exc


def get_current_user(
    claims: Annotated[TokenClaims, Depends(get_access_claims)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    user = db.scalar(
        select(User)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(
            User.id == claims.user_id,
            User.is_active.is_(True),
            AuthSession.id == claims.session_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
        )
    )
    if user is None:
        raise invalid_token()

    return user


def require_roles(*allowed_roles: UserRole) -> Callable[..., User]:
    def check_role(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions"
            )
        return user

    return check_role
