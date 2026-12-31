"""Passwords and session tokens. Only hashes of either are stored."""

import hashlib
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_CHARS = 12
MAX_PASSWORD_CHARS = 200  # hashing is deliberately slow, so very long input is refused
SESSION_LIFETIME = timedelta(days=14)

_hasher = PasswordHasher()
# Checked when there is no such account, so that the reply takes as long as for a wrong password.
_NO_ACCOUNT = _hasher.hash(secrets.token_urlsafe(32))


def normalise_email(email: str) -> str:
    return email.strip().casefold()


def hash_password(password: str) -> str:
    if not MIN_PASSWORD_CHARS <= len(password) <= MAX_PASSWORD_CHARS:
        raise ValueError(
            f"a password needs {MIN_PASSWORD_CHARS} to {MAX_PASSWORD_CHARS} characters"
        )
    return _hasher.hash(password)


def password_matches(password: str, stored: str | None) -> bool:
    try:
        _hasher.verify(stored or _NO_ACCOUNT, password)
    except (VerificationError, InvalidHashError):
        return False
    return stored is not None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """The token is long and random, so a fast hash is enough."""
    return hashlib.sha256(token.encode()).hexdigest()
