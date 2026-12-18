from secrets import token_urlsafe

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError


password_hasher = PasswordHasher(type=Type.ID)
dummy_hash = password_hasher.hash(token_urlsafe(32))


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, encoded_hash: str | None) -> bool:
    # Perform a hash verification for unknown accounts as well.
    try:
        password_hasher.verify(encoded_hash or dummy_hash, password)
    except (VerificationError, InvalidHashError):
        return False

    return bool(encoded_hash)
