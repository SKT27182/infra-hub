"""
PostgreSQL service implementation (superuser access to the shared server).
"""

import asyncio
import json
import logging
from typing import Any

import asyncpg
from pydantic import JsonValue

from app.config import settings
from app.errors import (
    ProtectedResourceError,
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceInputError,
    UpstreamError,
    UpstreamTimeoutError,
)
from app.serialization import MAX_PAYLOAD_BYTES, to_json_safe
from app.services.postgres.schemas import (
    PostgresConnection,
    PostgresDatabaseInfo,
    PostgresInfo,
    PostgresQueryResponse,
)
from app.validators import DATABASE_NAME_RE

from ..admin_access import admin_access_block
from ..base import BaseService

logger = logging.getLogger(__name__)

MAX_ROWS = 500
STATEMENT_TIMEOUT_MS = 10_000
POOL_MIN_SIZE = 1
POOL_MAX_SIZE = 3
SYSTEM_DATABASES = frozenset({"postgres", "template0", "template1"})


def protected_databases() -> frozenset[str]:
    """Databases that must never be dropped."""
    return SYSTEM_DATABASES | {settings.postgres_db, settings.infra_hub_db_name}


def quote_ident(name: str) -> str:
    """Double-quote a validated database name."""
    if not DATABASE_NAME_RE.fullmatch(name):
        raise ServiceInputError("Invalid database name")
    return '"' + name.replace('"', '""') + '"'


def _connect_kwargs(database: str) -> dict[str, Any]:
    endpoint = settings.postgres_endpoint
    return {
        "host": endpoint.host,
        "port": endpoint.port,
        "user": settings.postgres_user,
        "password": settings.postgres_password.get_secret_value(),
        "database": database,
        "timeout": settings.service_request_timeout_seconds,
        "server_settings": {"statement_timeout": str(STATEMENT_TIMEOUT_MS)},
    }


class PostgresService(BaseService):
    """PostgreSQL database service."""

    name = settings.postgres_service_name
    display_name = settings.postgres_display_name
    container_name = settings.postgres_container_name
    admin_url = settings.postgres_admin_url
    admin_container = settings.pgadmin_container_name

    @property
    def connection_url(self) -> str:
        return f"postgresql://{settings.service_public_host}:{settings.postgres_port}/{settings.postgres_db}"

    def __init__(self) -> None:
        self._pool: asyncpg.Pool | None = None
        self._lock = asyncio.Lock()

    async def _get_pool(self) -> asyncpg.Pool:
        """Small lazily-created superuser pool on the default database."""
        async with self._lock:
            if self._pool is None:
                self._pool = await asyncpg.create_pool(
                    min_size=POOL_MIN_SIZE,
                    max_size=POOL_MAX_SIZE,
                    **_connect_kwargs(settings.postgres_db),
                )
            return self._pool

    async def close(self) -> None:
        pool, self._pool = self._pool, None
        if pool is not None:
            await pool.close()

    async def _fetch_info(self) -> PostgresInfo:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            databases = await conn.fetch(
                "SELECT datname AS name, pg_database_size(datname) AS size "
                "FROM pg_database WHERE datistemplate = false ORDER BY datname LIMIT 501"
            )
            active = await conn.fetchval(
                "SELECT count(*) FROM pg_stat_activity WHERE state = 'active'"
            )
            max_conn = await conn.fetchval("SHOW max_connections")
            version = await conn.fetchval("SHOW server_version")
        status = await asyncio.to_thread(self.get_status)
        protected = {name.lower() for name in protected_databases()}
        return PostgresInfo(
            status=status,
            admin_access=admin_access_block(
                url=settings.postgres_admin_url,
                instructions=[
                    "Open pgAdmin and sign in with PGADMIN_EMAIL and PGADMIN_PASSWORD from the root .env.",
                    "Register a server pointing at host port POSTGRES_PORT with POSTGRES_USER credentials.",
                ],
                login={
                    "email_env": "PGADMIN_EMAIL",
                    "password_env": "PGADMIN_PASSWORD",
                },
            ),
            connection=PostgresConnection(
                url=self.connection_url,
                host=settings.service_public_host,
                port=settings.postgres_port,
                user=settings.postgres_user,
                password_env="POSTGRES_PASSWORD",
            ),
            databases=[
                PostgresDatabaseInfo(
                    name=row["name"],
                    size=row["size"],
                    protected=row["name"].lower() in protected,
                )
                for row in databases[:500]
            ],
            databases_truncated=len(databases) > 500,
            active_connections=int(active or 0),
            max_connections=int(max_conn) if max_conn else 100,
            version=str(version or "unknown"),
        )

    async def get_info(self) -> PostgresInfo:
        """Databases, connections and version."""
        async with self.upstream():
            return await self._fetch_info()

    async def overview_metric(self) -> tuple[str, int]:
        async with self.upstream(3.0):
            pool = await self._get_pool()
            async with pool.acquire() as conn:
                count = await conn.fetchval(
                    "SELECT count(*) FROM pg_database WHERE datistemplate = false"
                )
        return "databases", int(count)

    async def create_database(self, name: str) -> None:
        """Create a database; 409 if it exists."""
        quoted = quote_ident(name)
        async with self.upstream():
            pool = await self._get_pool()
            try:
                async with pool.acquire() as conn:
                    await conn.execute(f"CREATE DATABASE {quoted}")
            except asyncpg.DuplicateDatabaseError:
                raise ResourceConflictError("Database already exists") from None
            except asyncpg.InsufficientPrivilegeError:
                raise ProtectedResourceError(
                    "Not allowed to create this database"
                ) from None

    async def drop_database(self, name: str) -> None:
        """Drop a database; 403 for protected ones, 404 if absent, 409 if in use."""
        if name.lower() in {d.lower() for d in protected_databases()}:
            raise ProtectedResourceError(
                "This database is protected and cannot be dropped"
            )
        quoted = quote_ident(name)
        async with self.upstream():
            pool = await self._get_pool()
            try:
                async with pool.acquire() as conn:
                    await conn.execute(f"DROP DATABASE {quoted}")
            except asyncpg.InvalidCatalogNameError:
                raise ResourceNotFoundError("Database not found") from None
            except asyncpg.ObjectInUseError:
                raise ResourceConflictError("Database is in use") from None

    async def query(
        self, sql: str, database: str | None = None
    ) -> PostgresQueryResponse:
        """Run ONE privileged statement on a dedicated connection.

        ``prepare()`` uses the extended protocol, which refuses multiple
        statements; a literal containing ``;`` is therefore fine. Statements
        that cannot run inside a transaction block (CREATE DATABASE, VACUUM)
        run outside one; row-returning statements use a cursor inside one.
        """
        statement_sql = sql.strip()
        if not statement_sql:
            raise ServiceInputError("Query cannot be empty")
        target = (database or settings.postgres_db).strip()
        try:
            async with asyncio.timeout(settings.service_request_timeout_seconds + 5):
                return await self._run_statement(statement_sql, target)
        except TimeoutError:
            raise UpstreamTimeoutError("Query timed out") from None

    async def _run_statement(self, sql: str, database: str) -> PostgresQueryResponse:
        try:
            conn = await asyncpg.connect(**_connect_kwargs(database))
        except asyncpg.InvalidCatalogNameError:
            raise ResourceNotFoundError("Database not found") from None
        except (
            Exception
        ) as exc:  # noqa: BLE001 - connection phase; only the type is logged
            logger.error("Postgres connection failed (%s)", type(exc).__name__)
            raise UpstreamError("PostgreSQL request failed") from None
        try:
            statement = await conn.prepare(sql)
            if statement.get_attributes():
                async with conn.transaction():
                    cursor = await statement.cursor()
                    rows = await cursor.fetch(MAX_ROWS + 1)
                columns = [attribute.name for attribute in statement.get_attributes()]
                return self._build_response(database, rows, columns)
            command = await conn.execute(sql)
            return PostgresQueryResponse(
                database=database,
                command=command,
                row_count=0,
                truncated=False,
                columns=[],
                rows=[],
            )
        except asyncpg.QueryCanceledError:
            raise UpstreamTimeoutError("Query timed out") from None
        except asyncpg.PostgresError as exc:
            if "multiple commands" in str(exc).lower():
                raise ServiceInputError("Only one statement is allowed") from None
            raise ServiceInputError(f"SQL error: {exc.message}") from None
        except (OSError, asyncpg.InterfaceError):
            raise UpstreamError("PostgreSQL request failed") from None
        finally:
            await conn.close()

    @staticmethod
    def _build_response(
        database: str, rows: list[asyncpg.Record], columns: list[str]
    ) -> PostgresQueryResponse:
        truncated = len(rows) > MAX_ROWS
        reason = "row limit (500)" if truncated else None
        out: list[dict[str, JsonValue]] = []
        size = 0
        for row in rows[:MAX_ROWS]:
            converted: dict[str, JsonValue] = {
                key: to_json_safe(row[key]) for key in columns
            }
            size += len(json.dumps(converted))
            if size > MAX_PAYLOAD_BYTES:
                truncated, reason = True, "payload size limit (2 MiB)"
                break
            out.append(converted)
        return PostgresQueryResponse(
            database=database,
            command=None,
            row_count=len(out),
            truncated=truncated,
            truncation_reason=reason,
            columns=columns,
            rows=out,
        )
