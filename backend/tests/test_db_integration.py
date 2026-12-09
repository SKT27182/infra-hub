"""Integration tests against a live PostgreSQL (run with INFRA_HUB_INTEGRATION=1).

    INFRA_HUB_INTEGRATION=1 uv run pytest -m integration

They bootstrap the database named by the root ``.env`` (or the environment) and
therefore need the Compose PostgreSQL service to be running.
"""

import asyncio
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)

from app import cli
from app.config import settings
from app.db.session import build_engine, dispose_engine
from app.services import user_db

pytestmark = pytest.mark.integration


async def run_bootstrap() -> None:
    """Bootstrap, then drop the cached app engine (each test has its own loop)."""
    try:
        await cli.run_bootstrap(settings, timeout=90.0)
    finally:
        await dispose_engine()


@pytest_asyncio.fixture
async def bootstrapped() -> None:
    await run_bootstrap()


@pytest_asyncio.fixture
async def app_engine(bootstrapped: None) -> AsyncIterator[AsyncEngine]:
    engine = build_engine()
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def super_conn(bootstrapped: None) -> AsyncIterator[AsyncConnection]:
    engine = create_async_engine(
        settings.bootstrap_db_url(settings.infra_hub_db_name),
        isolation_level="AUTOCOMMIT",
    )
    async with engine.connect() as conn:
        yield conn
    await engine.dispose()


async def admin_row(conn: AsyncConnection) -> tuple[object, ...]:
    result = await conn.execute(
        text(
            "SELECT id, email, password_hash, token_version, updated_at "
            "FROM infra_hub.users WHERE lower(email) = lower(:e)"
        ),
        {"e": str(settings.initial_admin_email)},
    )
    row = result.one()
    return tuple(row)


@pytest.mark.asyncio
async def test_bootstrap_twice_leaves_admin_unchanged(
    super_conn: AsyncConnection,
) -> None:
    before = await admin_row(super_conn)
    await run_bootstrap()
    assert await admin_row(super_conn) == before


@pytest.mark.asyncio
async def test_app_role_has_dml_on_users(app_engine: AsyncEngine) -> None:
    async with app_engine.begin() as conn:
        inserted = await conn.execute(
            text(
                "INSERT INTO infra_hub.users (email, name, password_hash) "
                "VALUES ('it-dml@example.com', 'dml', 'x') RETURNING id"
            )
        )
        user_id: int = inserted.scalar_one()
        await conn.execute(
            text("UPDATE infra_hub.users SET name = 'dml2' WHERE id = :i"),
            {"i": user_id},
        )
        rows = await conn.execute(
            text("SELECT name FROM infra_hub.users WHERE id = :i"), {"i": user_id}
        )
        assert rows.scalar_one() == "dml2"
        await conn.execute(
            text("DELETE FROM infra_hub.users WHERE id = :i"), {"i": user_id}
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE infra_hub.x (id int)",
        "ALTER TABLE infra_hub.users ADD COLUMN sneaky int",
        "INSERT INTO public.alembic_version (version_num) VALUES ('x')",
    ],
)
async def test_app_role_cannot_change_schema_or_version_table(
    app_engine: AsyncEngine, statement: str
) -> None:
    with pytest.raises(DBAPIError, match="permission denied|must be owner"):
        async with app_engine.begin() as conn:
            await conn.exec_driver_sql(statement)


@pytest.mark.asyncio
async def test_migrator_owns_the_tables(super_conn: AsyncConnection) -> None:
    result = await super_conn.execute(
        text("SELECT tableowner FROM pg_tables WHERE schemaname = 'infra_hub'")
    )
    owners = {row[0] for row in result}
    assert owners == {settings.infra_hub_db_migrator_user}


@pytest.mark.asyncio
async def test_concurrent_disables_cannot_remove_the_last_active_user(
    app_engine: AsyncEngine, super_conn: AsyncConnection
) -> None:
    """Two concurrent disables of the only two active users: exactly one fails.

    Temporarily deactivates every other account in the integration database and
    restores it afterwards, so run this only against a disposable database.
    """
    snapshot = [
        row[0]
        for row in await super_conn.execute(
            text("SELECT id FROM infra_hub.users WHERE is_active")
        )
    ]
    emails = ("race-a@example.com", "race-b@example.com")
    try:
        await super_conn.execute(text("UPDATE infra_hub.users SET is_active = false"))
        for email in emails:
            await super_conn.execute(
                text(
                    "INSERT INTO infra_hub.users (email, name, password_hash) "
                    "VALUES (:e, 'race', 'x')"
                ),
                {"e": email},
            )
        maker = async_sessionmaker(app_engine, expire_on_commit=False)

        async def disable(email: str) -> object:
            async with maker() as session:
                return await user_db.disable_user(session, email)

        results = await asyncio.gather(
            *(disable(email) for email in emails), return_exceptions=True
        )
        refused = [r for r in results if isinstance(r, user_db.LastActiveUserError)]
        assert len(refused) == 1
        remaining = await super_conn.execute(
            text("SELECT count(*) FROM infra_hub.users WHERE is_active")
        )
        assert remaining.scalar_one() == 1
    finally:
        await super_conn.execute(
            text("DELETE FROM infra_hub.users WHERE email = ANY(:emails)"),
            {"emails": list(emails)},
        )
        await super_conn.execute(
            text("UPDATE infra_hub.users SET is_active = true WHERE id = ANY(:ids)"),
            {"ids": snapshot},
        )
