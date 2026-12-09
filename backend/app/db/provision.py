"""Provision Infra Hub's database roles, database and schema privileges.

Runs as the PostgreSQL bootstrap superuser. Role passwords are never placed in
SQL text by this module: they are sent as bound parameters to a server-side
``format('... PASSWORD %L', $1)`` call, which escapes the literal. The
resulting statement is executed without being logged.
"""

import asyncio
import logging
import re
import time
from collections.abc import Iterable

import asyncpg
from pydantic import SecretStr
from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.config import IDENTIFIER_PATTERN, Settings
from app.db.base import APP_SCHEMA

logger = logging.getLogger(__name__)

# Session-level advisory lock serializing concurrent provisioning runs.
PROVISION_LOCK_KEY = 7_340_117_002
_IDENTIFIER_RE = re.compile(IDENTIFIER_PATTERN)
_AUTH_ERRORS = (
    asyncpg.InvalidPasswordError,
    asyncpg.InvalidAuthorizationSpecificationError,
)


class ProvisionError(RuntimeError):
    """Provisioning failed; messages never contain secret values."""


class DatabaseAuthError(ProvisionError):
    """The server was reached but rejected the credentials."""


class DatabaseUnreachableError(ProvisionError):
    """The server could not be reached."""


def quote_ident(name: str) -> str:
    """Validate and double-quote a role, database or schema identifier."""
    if not _IDENTIFIER_RE.fullmatch(name):
        raise ProvisionError("Invalid SQL identifier")
    return '"' + name.replace('"', '""') + '"'


def grant_statements(
    database: str, schema: str, migrator: str, app: str
) -> tuple[list[str], list[str]]:
    """Return (database-level, schema-level) privilege statements (no secrets)."""
    db, sch, mig, usr = (quote_ident(v) for v in (database, schema, migrator, app))
    database_level = [
        f"REVOKE CONNECT ON DATABASE {db} FROM PUBLIC",
        f"GRANT CONNECT ON DATABASE {db} TO {usr}",
    ]
    schema_level = [
        f"CREATE SCHEMA IF NOT EXISTS {sch} AUTHORIZATION {mig}",
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
        f"GRANT USAGE ON SCHEMA {sch} TO {usr}",
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {mig} IN SCHEMA {sch} "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {usr}",
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {mig} IN SCHEMA {sch} "
        f"GRANT USAGE, SELECT ON SEQUENCES TO {usr}",
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {sch} TO {usr}",
        f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {sch} TO {usr}",
    ]
    return database_level, schema_level


def classify_connect_error(exc: BaseException) -> type[ProvisionError] | None:
    """Map a connection failure to auth vs unreachable (None if unrelated)."""
    seen: list[BaseException | None] = [exc]
    while seen:
        current = seen.pop()
        if current is None:
            continue
        if isinstance(current, _AUTH_ERRORS):
            return DatabaseAuthError
        if isinstance(current, OSError | TimeoutError):
            return DatabaseUnreachableError
        seen.extend([getattr(current, "orig", None), current.__cause__])
    return None


async def _execute_all(conn: AsyncConnection, statements: Iterable[str]) -> None:
    for statement in statements:
        await conn.exec_driver_sql(statement)


async def _role_exists(conn: AsyncConnection, name: str) -> bool:
    result = await conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": name}
    )
    return result.first() is not None


async def create_role_if_missing(
    conn: AsyncConnection, name: str, password: SecretStr
) -> bool:
    """Create a LOGIN role unless it exists; never alters an existing role."""
    if await _role_exists(conn, name):
        logger.info("Role %s already exists; password left unchanged", name)
        return False
    built = await conn.execute(
        text(
            "SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB "
            "NOCREATEROLE PASSWORD %L', CAST(:name AS text), CAST(:pw AS text))"
        ),
        {"name": name, "pw": password.get_secret_value()},
    )
    await conn.exec_driver_sql(str(built.scalar_one()))
    logger.info("Created role %s", name)
    return True


async def create_database_if_missing(
    conn: AsyncConnection, database: str, owner: str
) -> bool:
    """Create the Infra Hub database owned by the migrator role if absent."""
    result = await conn.execute(
        text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": database}
    )
    if result.first() is not None:
        logger.info("Database %s already exists", database)
        return False
    await conn.exec_driver_sql(
        f"CREATE DATABASE {quote_ident(database)} OWNER {quote_ident(owner)}"
    )
    logger.info("Created database %s", database)
    return True


async def verify_login(url: URL, label: str, timeout: float) -> None:
    """Fail with a value-free message unless the role can log in."""
    engine = create_async_engine(
        url, connect_args={"timeout": timeout}, hide_parameters=True
    )
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except (DBAPIError, OSError, TimeoutError) as exc:
        kind = classify_connect_error(exc)
        if kind is DatabaseAuthError:
            raise DatabaseAuthError(
                f"The {label} role exists but rejected the configured password; "
                "provisioning never rotates passwords"
            ) from None
        raise ProvisionError(f"Could not verify {label} role login") from exc
    finally:
        await engine.dispose()


async def provision(settings: Settings) -> None:
    """Create roles, database, schema and grants (idempotent, never rotating)."""
    migrator = settings.infra_hub_db_migrator_user
    app_role = settings.infra_hub_db_app_user
    database = settings.infra_hub_db_name
    database_level, schema_level = grant_statements(
        database, APP_SCHEMA, migrator, app_role
    )
    server = create_async_engine(
        settings.bootstrap_db_url(), isolation_level="AUTOCOMMIT", hide_parameters=True
    )
    try:
        async with server.connect() as conn:
            await conn.execute(
                text("SELECT pg_advisory_lock(:key)"), {"key": PROVISION_LOCK_KEY}
            )
            try:
                await create_role_if_missing(conn, migrator, settings.migrator_password)
                await create_role_if_missing(
                    conn, app_role, settings.infra_hub_db_app_password
                )
                await create_database_if_missing(conn, database, migrator)
                await _execute_all(conn, database_level)
            finally:
                await conn.execute(
                    text("SELECT pg_advisory_unlock(:key)"),
                    {"key": PROVISION_LOCK_KEY},
                )
    finally:
        await server.dispose()
    target = create_async_engine(
        settings.bootstrap_db_url(database),
        isolation_level="AUTOCOMMIT",
        hide_parameters=True,
    )
    try:
        async with target.connect() as conn:
            await _execute_all(conn, schema_level)
    finally:
        await target.dispose()
    timeout = settings.service_request_timeout_seconds
    await verify_login(settings.migrator_db_url, "migrator", timeout)
    await verify_login(settings.app_db_url, "application", timeout)
    logger.info("Provisioning complete")


async def wait_for_database(
    settings: Settings, timeout: float, interval: float = 1.0
) -> None:
    """Retry the superuser connection until ready; distinguish auth failures."""
    deadline = time.monotonic() + timeout
    attempt_timeout = min(settings.service_request_timeout_seconds, 5.0)
    last: type[ProvisionError] = DatabaseUnreachableError
    while True:
        engine = create_async_engine(
            settings.bootstrap_db_url(),
            connect_args={"timeout": attempt_timeout},
            hide_parameters=True,
        )
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            logger.info("PostgreSQL is ready")
            return
        except (DBAPIError, OSError, TimeoutError) as exc:
            kind = classify_connect_error(exc)
            if kind is DatabaseAuthError:
                raise DatabaseAuthError(
                    "PostgreSQL rejected POSTGRES_USER/POSTGRES_PASSWORD; "
                    "if the volume predates a changed password, reset it with `make reset CONFIRM=infra-hub` (this deletes all infra-hub data)"
                ) from None
            last = kind or DatabaseUnreachableError
        finally:
            await engine.dispose()
        if time.monotonic() >= deadline:
            raise last(
                f"PostgreSQL was not ready within {timeout:.0f} seconds"
            ) from None
        await asyncio.sleep(interval)
