"""Authentication endpoints: bearer-token login, logout and own-account changes."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import security as auth
from app.auth import user_db
from app.auth.login_throttle import login_throttle
from app.auth.user_db import PublicUser, UserStoreUnavailableError
from app.config import settings
from app.db.models import User
from app.db.session import get_session

router = APIRouter(prefix="/auth", tags=["Auth"])

CurrentUser = Annotated[User, Depends(auth.get_current_user)]
DbSession = Annotated[AsyncSession, Depends(get_session)]


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=auth.MAX_PASSWORD_LENGTH)


class TokenResponse(BaseModel):
    """Access token plus the signed-in user."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Token lifetime in seconds")
    user: PublicUser


class ProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=255)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Reject blank display names after normalization."""
        normalized = value.strip()
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=auth.MAX_PASSWORD_LENGTH)
    new_password: str = Field(
        min_length=auth.MIN_PASSWORD_LENGTH, max_length=auth.MAX_PASSWORD_LENGTH
    )


def token_response(user: User) -> TokenResponse:
    """Issue a token for ``user`` and wrap it with the public profile."""
    return TokenResponse(
        access_token=auth.create_access_token(user),
        expires_in=settings.access_token_minutes * 60,
        user=PublicUser.model_validate(user),
    )


def _store_unavailable(exc: UserStoreUnavailableError) -> HTTPException:
    return HTTPException(status_code=503, detail="Authentication store unavailable")


def _throttle_keys(request: Request, email: str) -> tuple[str, str]:
    host = request.client.host if request.client else "local"
    return f"ip:{host}", f"email:{email.strip().lower()}"


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest, request: Request, session: DbSession
) -> TokenResponse:
    """Exchange email and password for a bearer access token.

    Failed attempts are throttled per client IP and per email (in-process
    state; run a single worker in production).
    """
    ip_key, email_key = _throttle_keys(request, body.email)
    retry_after = login_throttle.retry_after(ip_key, email_key)
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        user = await user_db.get_by_email(session, body.email)
    except UserStoreUnavailableError as exc:
        raise _store_unavailable(exc) from exc
    usable = user is not None and user.is_active
    # Always verify (against a dummy hash if needed) to equalize timing.
    candidate = user.password_hash if user is not None and usable else auth.DUMMY_HASH
    verified = await auth.verify_password(body.password, candidate)
    if user is None or not usable or not verified:
        login_throttle.record_failure(ip_key, email_key)
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    login_throttle.clear(email_key)
    try:
        refreshed = await user_db.record_login(session, user.id)
    except UserStoreUnavailableError as exc:
        raise _store_unavailable(exc) from exc
    return token_response(refreshed or user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(current: CurrentUser, session: DbSession) -> Response:
    """Revoke ALL of the caller's tokens (signs out every device)."""
    try:
        await user_db.revoke_tokens(session, current.id)
    except UserStoreUnavailableError as exc:
        raise _store_unavailable(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=PublicUser)
async def get_me(current: CurrentUser) -> PublicUser:
    """Return the signed-in user."""
    return PublicUser.model_validate(current)


@router.patch("/me/profile", response_model=PublicUser)
async def update_profile(
    body: ProfileUpdate, current: CurrentUser, session: DbSession
) -> PublicUser:
    """Update the display name."""
    try:
        updated = await user_db.update_profile(session, current.id, body.name)
    except UserStoreUnavailableError as exc:
        raise _store_unavailable(exc) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="User not found")
    return PublicUser.model_validate(updated)


@router.post("/me/password", response_model=TokenResponse)
async def change_password(
    body: PasswordChange, current: CurrentUser, session: DbSession
) -> TokenResponse:
    """Change the password, revoke every other session, return a fresh token."""
    # A stolen token must not allow brute-forcing the current password.
    key = f"pwchange:{current.id}"
    retry_after = login_throttle.retry_after(key)
    if retry_after:
        raise HTTPException(
            status_code=429,
            detail="Too many password attempts",
            headers={"Retry-After": str(retry_after)},
        )
    if not await auth.verify_password(body.current_password, current.password_hash):
        login_throttle.record_failure(key)
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    login_throttle.clear(key)
    new_hash = await auth.hash_password(body.new_password)
    try:
        changed = await user_db.change_password(session, current.id, new_hash)
    except UserStoreUnavailableError as exc:
        raise _store_unavailable(exc) from exc
    if changed is None:
        raise HTTPException(status_code=404, detail="User not found")
    return token_response(changed)
