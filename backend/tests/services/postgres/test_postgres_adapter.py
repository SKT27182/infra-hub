"""Adapter unit tests with fake drivers (no live services needed)."""

import datetime as dt
import ipaddress
import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import asyncpg
import pytest

from app.config import settings
from app.errors import (
    ProtectedResourceError,
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceInputError,
    UpstreamError,
    UpstreamTimeoutError,
)
from app.serialization import MAX_CELL_BYTES, to_json_safe
from app.services.postgres import PostgresService
from app.services.postgres.adapter import protected_databases


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["postgres", "template0", "template1", "POSTGRES"])
async def test_postgres_system_databases_are_never_dropped(name: str) -> None:
    with pytest.raises(ProtectedResourceError):
        await PostgresService().drop_database(name)


@pytest.mark.asyncio
async def test_postgres_configured_and_infra_hub_databases_are_protected() -> None:
    assert settings.infra_hub_db_name in protected_databases()
    assert settings.postgres_db in protected_databases()
    for name in (settings.infra_hub_db_name, settings.postgres_db):
        with pytest.raises(ProtectedResourceError):
            await PostgresService().drop_database(name)


class _Conn:
    def __init__(self, error: Exception | None) -> None:
        self.error = error
        self.sql: list[str] = []

    async def __aenter__(self) -> _Conn:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def execute(self, sql: str) -> str:
        self.sql.append(sql)
        if self.error:
            raise self.error
        return "OK"


def _pool(conn: _Conn) -> Any:
    return SimpleNamespace(acquire=lambda: conn, close=AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("op", "error", "expected"),
    [
        ("create", asyncpg.DuplicateDatabaseError("x"), ResourceConflictError),
        ("drop", asyncpg.InvalidCatalogNameError("x"), ResourceNotFoundError),
        ("drop", asyncpg.ObjectInUseError("x"), ResourceConflictError),
        ("drop", OSError("boom"), UpstreamError),
    ],
)
async def test_postgres_driver_errors_are_mapped(
    op: str, error: Exception, expected: type[Exception]
) -> None:
    service = PostgresService()
    conn = _Conn(error)
    service._pool = _pool(conn)
    action = service.create_database if op == "create" else service.drop_database
    with pytest.raises(expected):
        await action("ih_test_db")
    assert conn.sql[0].startswith(
        "CREATE DATABASE" if op == "create" else "DROP DATABASE"
    )
    assert "FORCE" not in conn.sql[0]


@pytest.mark.asyncio
async def test_postgres_drop_quotes_the_identifier() -> None:
    service = PostgresService()
    conn = _Conn(None)
    service._pool = _pool(conn)
    await service.drop_database("ih_test_db")
    assert conn.sql == ['DROP DATABASE "ih_test_db"']


class _Stmt:
    def __init__(self, attributes: list[str], rows: list[dict[str, Any]]) -> None:
        self._attributes = [SimpleNamespace(name=a) for a in attributes]
        self._rows = rows

    def get_attributes(self) -> list[Any]:
        return self._attributes

    async def cursor(self) -> Any:
        rows = self._rows
        return SimpleNamespace(fetch=AsyncMock(side_effect=lambda n: rows[:n]))


class _QueryConn:
    def __init__(
        self, stmt: _Stmt | Exception, execute: str = "CREATE DATABASE"
    ) -> None:
        self.stmt = stmt
        self.executed: list[str] = []
        self._execute = execute
        self.closed = False

    async def prepare(self, sql: str) -> _Stmt:
        if isinstance(self.stmt, Exception):
            raise self.stmt
        return self.stmt

    def transaction(self) -> Any:
        return _Conn(None)

    async def execute(self, sql: str) -> str:
        self.executed.append(sql)
        return self._execute

    async def close(self) -> None:
        self.closed = True


def _patch_connect(monkeypatch: pytest.MonkeyPatch, conn: _QueryConn) -> None:
    monkeypatch.setattr(asyncpg, "connect", AsyncMock(return_value=conn))


@pytest.mark.asyncio
async def test_query_with_semicolon_inside_a_literal_is_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _QueryConn(_Stmt(["x"], [{"x": "a;b"}]))
    _patch_connect(monkeypatch, conn)
    result = await PostgresService().query("SELECT 'a;b' AS x;")
    assert result.rows == [{"x": "a;b"}] and result.columns == ["x"]
    assert conn.closed


@pytest.mark.asyncio
async def test_multiple_statements_map_to_422(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _QueryConn(
        asyncpg.PostgresSyntaxError(
            "cannot insert multiple commands into a prepared statement"
        )
    )
    _patch_connect(monkeypatch, conn)
    with pytest.raises(ServiceInputError, match="Only one statement"):
        await PostgresService().query("SELECT 1; SELECT 2")
    assert conn.closed


@pytest.mark.asyncio
async def test_non_transactional_statements_use_execute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn = _QueryConn(_Stmt([], []), execute="VACUUM")
    _patch_connect(monkeypatch, conn)
    result = await PostgresService().query("VACUUM")
    assert result.command == "VACUUM" and conn.executed == ["VACUUM"]


@pytest.mark.asyncio
async def test_row_limit_truncates_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"n": i} for i in range(700)]
    _patch_connect(monkeypatch, _QueryConn(_Stmt(["n"], rows)))
    result = await PostgresService().query("SELECT n FROM t")
    assert result.row_count == 500 and result.truncated
    assert result.truncation_reason == "row limit (500)"


@pytest.mark.asyncio
async def test_total_payload_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"v": "x" * 9000} for _ in range(400)]
    _patch_connect(monkeypatch, _QueryConn(_Stmt(["v"], rows)))
    result = await PostgresService().query("SELECT v FROM t")
    assert result.truncated and "payload" in (result.truncation_reason or "")
    assert result.row_count < 400


@pytest.mark.asyncio
async def test_sql_errors_are_422_timeouts_504_and_unknown_db_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_connect(monkeypatch, _QueryConn(asyncpg.UndefinedTableError("relation x")))
    with pytest.raises(ServiceInputError, match="SQL error"):
        await PostgresService().query("SELECT * FROM x")
    _patch_connect(monkeypatch, _QueryConn(asyncpg.QueryCanceledError("timeout")))
    with pytest.raises(UpstreamTimeoutError):
        await PostgresService().query("SELECT pg_sleep(99)")
    monkeypatch.setattr(
        asyncpg, "connect", AsyncMock(side_effect=asyncpg.InvalidCatalogNameError("x"))
    )
    with pytest.raises(ResourceNotFoundError):
        await PostgresService().query("SELECT 1", "nope")
    monkeypatch.setattr(
        asyncpg, "connect", AsyncMock(side_effect=asyncpg.InvalidPasswordError("x"))
    )
    with pytest.raises(UpstreamError):
        await PostgresService().query("SELECT 1")


def test_json_conversion_of_awkward_postgres_types() -> None:
    value = {
        "bytes": b"\x00\xff" * 4,
        "bigbytes": b"a" * 5000,
        "dec": Decimal("1.50"),
        "uuid": uuid.UUID(int=1),
        "ts": dt.datetime(2026, 1, 2, 3, 4, 5, tzinfo=dt.UTC),
        "date": dt.date(2026, 1, 2),
        "interval": dt.timedelta(days=1, seconds=5),
        "inet": ipaddress.ip_address("10.0.0.1"),
        "net": ipaddress.ip_network("10.0.0.0/8"),
        "array": [1, [2, 3], None],
        "nan": float("nan"),
        "inf": float("inf"),
        "set": {1},
        "range": asyncpg.Range(1, 5),
        "huge": "é" * 50_000,
        "obj": object(),
    }
    out = to_json_safe(value)
    assert isinstance(out, dict)
    assert out["bytes"] == "\\x00ff00ff00ff00ff"
    assert str(out["bigbytes"]).endswith("[truncated]")
    assert out["dec"] == "1.50" and out["uuid"].endswith("0001")  # type: ignore[union-attr]
    assert out["ts"] == "2026-01-02T03:04:05+00:00" and out["date"] == "2026-01-02"
    assert out["interval"] == "1 day, 0:00:05" and out["inet"] == "10.0.0.1"
    assert out["net"] == "10.0.0.0/8" and out["array"] == [1, [2, 3], None]
    assert out["nan"] == "nan" and out["inf"] == "inf" and out["set"] == [1]
    assert out["range"] == {
        "lower": 1,
        "upper": 5,
        "lower_inc": True,
        "upper_inc": False,
        "empty": False,
    }
    assert len(str(out["huge"]).encode()) <= MAX_CELL_BYTES + 20
    assert isinstance(out["obj"], str)
