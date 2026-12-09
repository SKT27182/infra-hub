"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import json
import uuid
from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio

from app.config import settings
from app.errors import (
    ProtectedResourceError,
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceInputError,
)
from app.services.registry import close_all, postgres

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


def unique(prefix: str = "ih_test_") -> str:
    return prefix + uuid.uuid4().hex[:10]


@pytest.mark.asyncio
async def test_postgres_create_conflict_in_use_and_drop() -> None:
    name = unique()
    await postgres.create_database(name)
    try:
        with pytest.raises(ResourceConflictError, match="already exists"):
            await postgres.create_database(name)
        conn = await asyncpg.connect(
            host=settings.postgres_endpoint.host,
            port=settings.postgres_endpoint.port,
            user=settings.postgres_user,
            password=settings.postgres_password.get_secret_value(),
            database=name,
        )
        try:
            with pytest.raises(ResourceConflictError, match="in use"):
                await postgres.drop_database(name)
        finally:
            await conn.close()
    finally:
        await postgres.drop_database(name)
    with pytest.raises(ResourceNotFoundError):
        await postgres.drop_database(name)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["postgres", "template0", "template1"])
async def test_postgres_protected_databases(name: str) -> None:
    with pytest.raises(ProtectedResourceError):
        await postgres.drop_database(name)
    with pytest.raises(ProtectedResourceError):
        await postgres.drop_database(settings.infra_hub_db_name)


@pytest.mark.asyncio
async def test_postgres_query_matrix() -> None:
    name = unique()
    await postgres.create_database(name)
    try:
        literal = await postgres.query("SELECT 'a;b' AS x;", name)
        assert literal.rows == [{"x": "a;b"}]

        with pytest.raises(ServiceInputError, match="Only one statement"):
            await postgres.query("SELECT 1; SELECT 2", name)

        created = await postgres.query("CREATE TABLE t (id serial, v text)", name)
        assert created.command == "CREATE TABLE"
        inserted = await postgres.query(
            "INSERT INTO t (v) VALUES ('a'), ('b') RETURNING id, v", name
        )
        assert inserted.row_count == 2 and inserted.columns == ["id", "v"]
        vacuum = await postgres.query("VACUUM t", name)
        assert vacuum.command == "VACUUM"
        other = unique()
        made = await postgres.query(f'CREATE DATABASE "{other}"', name)
        assert made.command == "CREATE DATABASE"
        await postgres.drop_database(other)

        big = await postgres.query("SELECT generate_series(1, 700) AS n", name)
        assert big.row_count == 500 and big.truncated

        empty = await postgres.query("SELECT 1 AS a WHERE false", name)
        assert empty.rows == [] and empty.columns == ["a"]

        with pytest.raises(ServiceInputError, match="SQL error"):
            await postgres.query("SELEC 1", name)

        types = await postgres.query(
            """SELECT '\\xdeadbeef'::bytea AS b, 1.50::numeric AS d,
                      '6f9619ff-8b86-d011-b42d-00c04fc964ff'::uuid AS u,
                      now() AS ts, interval '1 day 2 hours' AS iv,
                      int4range(1,5) AS rng, ARRAY[1,2,3] AS arr,
                      '{"a": [1, 2]}'::jsonb AS js, '10.0.0.1'::inet AS ip,
                      '10.0.0.0/8'::cidr AS net, date '2026-01-02' AS dt,
                      repeat('x', 20000) AS big, NULL AS nothing""",
            name,
        )
        row = types.rows[0]
        json.dumps(row)  # must be fully JSON-safe
        assert row["b"] == "\\xdeadbeef" and row["d"] == "1.50"
        assert row["u"] == "6f9619ff-8b86-d011-b42d-00c04fc964ff"
        assert row["iv"] == "1 day, 2:00:00" and row["arr"] == [1, 2, 3]
        assert row["ip"] == "10.0.0.1" and row["net"] == "10.0.0.0/8"
        assert row["rng"] == {
            "lower": 1,
            "upper": 5,
            "lower_inc": True,
            "upper_inc": False,
            "empty": False,
        }
        assert row["nothing"] is None
        assert str(row["big"]).endswith("[truncated]")
    finally:
        await postgres.drop_database(name)


@pytest.mark.asyncio
async def test_postgres_statement_timeout_is_enforced() -> None:
    from app.errors import UpstreamTimeoutError

    with pytest.raises(UpstreamTimeoutError):
        await postgres.query("SELECT pg_sleep(30)")
