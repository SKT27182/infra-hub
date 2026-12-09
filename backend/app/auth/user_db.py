"""User repository on top of the SQLAlchemy session (application role)."""

import functools
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User

logger = logging.getLogger(__name__)

# Serializes first-run admin seeding (transaction-scoped advisory lock).
SEED_LOCK_KEY = 7_340_117_003


class UserStoreUnavailableError(RuntimeError):
    """Raised when the user store cannot be reached."""


class UserExistsError(RuntimeError):
    """A user with this email already exists."""


class UserNotFoundError(RuntimeError):
    """No user has this email."""


class LastActiveUserError(RuntimeError):
    """Refused: this would leave no active administrator."""


class PublicUser(BaseModel):
    """User fields safe to return to clients (never hash or token version)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None


def store_errors[**P, R](
    func_: Callable[P, Awaitable[R]],
) -> Callable[P, Awaitable[R]]:
    """Map database and connection failures to ``UserStoreUnavailableError``."""

    @functools.wraps(func_)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await func_(*args, **kwargs)
        except (OperationalError, DBAPIError, OSError, TimeoutError) as exc:
            logger.error("User store failure: %s", type(exc).__name__)
            raise UserStoreUnavailableError("User database is unavailable") from exc

    return wrapper


@store_errors
async def get_by_email(session: AsyncSession, email: str) -> User | None:
    """Look a user up by email, case-insensitively."""
    stmt = select(User).where(func.lower(User.email) == email.strip().lower())
    return (await session.scalars(stmt)).one_or_none()


@store_errors
async def get_by_id(session: AsyncSession, user_id: int) -> User | None:
    """Look a user up by primary key."""
    return await session.get(User, user_id)


@store_errors
async def update_profile(session: AsyncSession, user_id: int, name: str) -> User | None:
    """Update the display name; returns the updated user, or None if missing."""
    stmt = (
        update(User)
        .where(User.id == user_id)
        .values(name=name.strip(), updated_at=func.now())
        .returning(User)
    )
    user = (await session.scalars(stmt)).one_or_none()
    await session.commit()
    return user


@store_errors
async def change_password(
    session: AsyncSession, user_id: int, password_hash: str
) -> User | None:
    """Replace the hash and bump ``token_version`` to revoke existing tokens."""
    stmt = (
        update(User)
        .where(User.id == user_id)
        .values(
            password_hash=password_hash,
            token_version=User.token_version + 1,
            updated_at=func.now(),
        )
        .returning(User)
    )
    user = (await session.scalars(stmt)).one_or_none()
    await session.commit()
    return user


@store_errors
async def revoke_tokens(session: AsyncSession, user_id: int) -> None:
    """Invalidate every token of a user by bumping ``token_version``."""
    await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(token_version=User.token_version + 1, updated_at=func.now())
    )
    await session.commit()


@store_errors
async def record_login(session: AsyncSession, user_id: int) -> User | None:
    """Stamp ``last_login_at`` after a successful sign-in."""
    stmt = (
        update(User)
        .where(User.id == user_id)
        .values(last_login_at=func.now())
        .returning(User)
    )
    user = (await session.scalars(stmt)).one_or_none()
    await session.commit()
    return user


@store_errors
async def create_user(
    session: AsyncSession, email: str, name: str, password_hash: str
) -> User:
    """Create an active user; raises ``UserExistsError`` for a duplicate email."""
    normalized = email.strip().lower()
    if await get_by_email(session, normalized) is not None:
        raise UserExistsError("A user with this email already exists")
    user = User(
        email=normalized, name=name.strip(), password_hash=password_hash, is_active=True
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise UserExistsError("A user with this email already exists") from exc
    return user


@store_errors
async def list_users(session: AsyncSession) -> list[User]:
    """All users ordered by email."""
    return list((await session.scalars(select(User).order_by(User.email))).all())


@store_errors
async def enable_user(session: AsyncSession, email: str) -> User:
    """Re-activate a user."""
    user = await get_by_email(session, email)
    if user is None:
        raise UserNotFoundError("No user with this email")
    user.is_active = True
    user.updated_at = func.now()
    await session.commit()
    return user


@store_errors
async def disable_user(session: AsyncSession, email: str) -> User:
    """Disable a user and revoke their tokens, never the last active account.

    The check and the change share one transaction; every active row is locked
    (``FOR UPDATE``, ordered by id) so concurrent disables serialize and cannot
    both pass the check.
    """
    normalized = email.strip().lower()
    active = (
        await session.scalars(
            select(User).where(User.is_active).order_by(User.id).with_for_update()
        )
    ).all()
    target = next((u for u in active if u.email.lower() == normalized), None)
    if target is None:
        await session.rollback()
        existing = await get_by_email(session, normalized)
        if existing is None:
            raise UserNotFoundError("No user with this email")
        return existing  # already disabled
    if len(active) == 1:
        await session.rollback()
        raise LastActiveUserError("Refusing to disable the last active user")
    target.is_active = False
    target.token_version += 1
    target.updated_at = func.now()
    await session.commit()
    return target


@store_errors
async def seed_initial_admin(
    session: AsyncSession, email: str, hash_password: Callable[[], Awaitable[str]]
) -> bool:
    """Create the initial admin only if no user has this email.

    Never updates, reactivates or resets an existing row. ``hash_password`` is
    called only when a row will be inserted. Returns True when created.
    """
    normalized = email.strip().lower()
    await session.execute(
        text("SELECT pg_advisory_xact_lock(:key)"), {"key": SEED_LOCK_KEY}
    )
    if await get_by_email(session, normalized) is not None:
        await session.rollback()
        return False
    session.add(
        User(
            email=normalized,
            name=normalized.split("@", 1)[0],
            password_hash=await hash_password(),
            is_active=True,
        )
    )
    await session.commit()
    return True
