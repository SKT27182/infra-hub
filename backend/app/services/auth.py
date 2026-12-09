"""Argon2id password hashing and JWT bearer authentication.

Tokens are HS256 JWTs signed with ``JWT_SECRET``. The algorithm is fixed on the
server for both signing and verification and is never read from the token.
Claims: ``sub`` (user id), ``iss``, ``aud``, ``iat``, ``nbf``, ``exp``,
``jti`` and ``ver`` (the user's ``token_version``). Every request reloads the
user and requires ``is_active`` and a matching ``ver``, so disabling an account,
changing a password or logging out revokes all existing tokens immediately.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import uuid4

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import User
from app.db.session import get_session

logger = logging.getLogger(__name__)

JWT_ALGORITHM = "HS256"
REQUIRED_CLAIMS = ["exp", "iat", "nbf", "iss", "aud", "sub", "jti", "ver"]
LEEWAY_SECONDS = 5
MAX_CONCURRENT_HASHES = 4
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256

_password_hash = PasswordHash((Argon2Hasher(),))
# Bounds concurrent Argon2 work (CPU and memory) during a login flood.
_hash_slots = asyncio.Semaphore(MAX_CONCURRENT_HASHES)
# Verified for unknown/inactive accounts so timing does not reveal existence.
DUMMY_HASH = _password_hash.hash("infra-hub-dummy-password-for-timing")

bearer_scheme = HTTPBearer(
    auto_error=False, description="Access token from POST /api/v2/auth/login"
)


class PasswordPolicyError(ValueError):
    """The password does not satisfy the length policy."""


def validate_new_password(password: str) -> str:
    """Return the password if it is 12-256 characters, else raise."""
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError(
            f"Password must be {MIN_PASSWORD_LENGTH}-{MAX_PASSWORD_LENGTH} characters"
        )
    return password


async def hash_password(password: str) -> str:
    """Hash with Argon2id off the event loop, bounded by a semaphore."""
    async with _hash_slots:
        return await asyncio.to_thread(_password_hash.hash, password)


async def verify_password(password: str, password_hash: str) -> bool:
    """Verify off the event loop; malformed hashes verify as False."""
    async with _hash_slots:
        try:
            return await asyncio.to_thread(
                _password_hash.verify, password, password_hash
            )
        except PwdlibError:
            return False


def create_access_token(user: User, now: datetime | None = None) -> str:
    """Issue a signed access token for ``user`` (``now`` is injectable)."""
    issued = now or datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "ver": user.token_version,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": issued,
        "nbf": issued,
        "exp": issued + timedelta(minutes=settings.access_token_minutes),
        "jti": str(uuid4()),
    }
    return jwt.encode(
        payload, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM
    )


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Validate a token; returns claims, or None for any failure."""
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            leeway=LEEWAY_SECONDS,
            options={"require": REQUIRED_CLAIMS},
        )
    except jwt.PyJWTError:
        return None
    return claims


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _claim_user_id(claims: dict[str, Any]) -> int | None:
    try:
        return int(claims["sub"])
    except (TypeError, ValueError):
        return None


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> User:
    """Resolve the active user for a valid bearer token (reloaded every call)."""
    from app.services import user_db

    if credentials is None:
        raise _unauthorized()
    claims = decode_access_token(credentials.credentials)
    user_id = _claim_user_id(claims) if claims else None
    if claims is None or user_id is None or not isinstance(claims["ver"], int):
        raise _unauthorized()
    try:
        user = await user_db.get_by_id(session, user_id)
    except user_db.UserStoreUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail="Authentication store unavailable"
        ) from exc
    if user is None or not user.is_active or user.token_version != claims["ver"]:
        raise _unauthorized()
    return user
