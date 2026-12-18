import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Literal
from uuid import UUID

import jwt

from app.core.config import load_environment


ACCESS_TOKEN_LIFETIME = timedelta(minutes=15)
REFRESH_SESSION_LIFETIME = timedelta(days=7)
JWT_ALGORITHM = "HS256"
JWT_ISSUER = "resolveai"
JWT_AUDIENCE = "resolveai-api"
TokenType = Literal["access", "refresh"]


@dataclass(frozen=True)
class TokenClaims:
    user_id: UUID
    session_id: UUID
    token_id: UUID


@lru_cache(maxsize=1)
def get_jwt_secret() -> str:
    load_environment()
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("Set JWT_SECRET_KEY to a random secret of at least 32 bytes.")
    return secret


def create_token(
    claims: TokenClaims, token_type: TokenType, issued_at: datetime, expires_at: datetime
) -> str:
    return jwt.encode(
        {
            "sub": str(claims.user_id),
            "sid": str(claims.session_id),
            "jti": str(claims.token_id),
            "type": token_type,
            "iat": issued_at,
            "exp": expires_at,
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
        },
        get_jwt_secret(),
        algorithm=JWT_ALGORITHM,
    )


def decode_token(token: str, expected_type: TokenType) -> TokenClaims:
    payload = jwt.decode(
        token,
        get_jwt_secret(),
        algorithms=[JWT_ALGORITHM],
        audience=JWT_AUDIENCE,
        issuer=JWT_ISSUER,
        options={"require": ["sub", "sid", "jti", "type", "iat", "exp", "iss", "aud"]},
    )
    if payload["type"] != expected_type:
        raise jwt.InvalidTokenError("Unexpected token type")

    try:
        return TokenClaims(
            user_id=UUID(payload["sub"]),
            session_id=UUID(payload["sid"]),
            token_id=UUID(payload["jti"]),
        )
    except (ValueError, TypeError, AttributeError) as exc:
        raise jwt.InvalidTokenError("Invalid token claims") from exc
