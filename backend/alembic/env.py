"""Async Alembic environment running as the migrator role."""

import asyncio
from collections.abc import MutableMapping
from typing import Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app.config import settings
from app.db import models  # noqa: F401  (registers tables on Base.metadata)
from app.db.base import APP_SCHEMA, Base

ParentKey = Literal["schema_name", "table_name", "schema_qualified_table_name"]

# Serializes concurrent migration runs (transaction-scoped advisory lock).
MIGRATION_LOCK_KEY = 7_340_117_001

target_metadata = Base.metadata
# alembic_version lives in "public", outside the schema where default
# privileges grant DML to the application role.
VERSION_TABLE_SCHEMA = "public"


def include_name(
    name: str | None, type_: str, parent_names: MutableMapping[ParentKey, str | None]
) -> bool:
    """Compare only the Infra Hub schema (ignores public.alembic_version etc.)."""
    if type_ == "schema":
        return name == APP_SCHEMA
    return True


def configure_context(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_schemas=True,
        include_name=include_name,
        version_table_schema=VERSION_TABLE_SCHEMA,
        compare_type=True,
    )


def do_run_migrations(connection: Connection) -> None:
    configure_context(connection)
    with context.begin_transaction():
        connection.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY}
        )
        context.run_migrations()


async def run_async_migrations() -> None:
    # The URL object goes straight to the engine: passwords are never passed
    # through Alembic's ConfigParser (which would interpolate "%").
    engine = create_async_engine(settings.migrator_db_url, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_offline() -> None:
    context.configure(
        url=settings.migrator_db_url.render_as_string(hide_password=True),
        target_metadata=target_metadata,
        include_schemas=True,
        version_table_schema=VERSION_TABLE_SCHEMA,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())
