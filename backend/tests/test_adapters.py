"""Adapter unit tests with fake drivers (no live services needed)."""

import asyncio
import datetime as dt
import ipaddress
import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
from minio.error import S3Error
from opensearchpy.exceptions import NotFoundError
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config import settings
from app.errors import (
    ConfirmationRequiredError,
    ProtectedResourceError,
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceInputError,
    UpstreamError,
    UpstreamTimeoutError,
)
from app.schemas import (
    MongoFindParams,
    Neo4jCypherParams,
    QdrantScrollParams,
)
from app.serialization import MAX_CELL_BYTES, decode_bytes, to_json_safe
from app.services import mongodb as mongodb_module
from app.services import opensearch as opensearch_module
from app.services import overview, redis_policy
from app.services.mongodb import (
    MongoDBService,
    build_sort,
    reject_server_side_javascript,
)
from app.services.neo4j import Neo4jService
from app.services.opensearch import OpenSearchService, check_deletable, clamp_size
from app.services.postgres import PostgresService, protected_databases
from app.services.qdrant import QdrantService
from app.services.redis import RedisService, convert_result
from app.services.registry import SERVICES, close_all
from app.services.rustfs import RustFSService

# --- item 3: protected resources ------------------------------------------------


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


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["admin", "config", "local"])
async def test_mongo_system_databases_are_never_dropped(name: str) -> None:
    with pytest.raises(ProtectedResourceError):
        await MongoDBService().drop_database(name)


@pytest.mark.parametrize(
    "name", [".kibana", "_all", "*", "logs-*", "a,b", "_x", ".opendistro"]
)
def test_opensearch_protected_targets_are_403(name: str) -> None:
    with pytest.raises(ProtectedResourceError):
        check_deletable(name)


@pytest.mark.parametrize("name", ["UPPER", "has space", "a#b", "a/b"])
def test_opensearch_invalid_names_are_422(name: str) -> None:
    with pytest.raises(ServiceInputError):
        check_deletable(name)


def test_opensearch_clamps_size() -> None:
    assert clamp_size(10_000, 10) == 100
    assert clamp_size(0, 10) == 1
    assert clamp_size("x", 7) == 7
    assert clamp_size(None, 10) == 10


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


# --- item 6: postgres query -----------------------------------------------------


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


# --- item 7: redis -------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "MONITOR",
        "subscribe",
        "PSUBSCRIBE",
        "SSUBSCRIBE",
        "SYNC",
        "PSYNC",
        "blpop",
        "BRPOP",
        "BLMOVE",
        "BZPOPMIN",
        "BZPOPMAX",
        "BLMPOP",
        "BZMPOP",
        "WAIT",
        "WAITAOF",
        "CLIENT PAUSE",
        "client  pause",
        "DEBUG SLEEP",
    ],
)
def test_blocking_commands_are_rejected(command: str) -> None:
    with pytest.raises(ServiceInputError):
        redis_policy.check_command(command, ["1"], confirm=True)


def test_blocking_subcommands_given_as_args_and_block_option() -> None:
    with pytest.raises(ServiceInputError):
        redis_policy.check_command("CLIENT", ["pause", 100], confirm=True)
    with pytest.raises(ServiceInputError):
        redis_policy.check_command(
            "XREAD", ["count", 1, "block", 0, "streams", "s", "$"], True
        )
    redis_policy.check_command("XREAD", ["count", 1, "streams", "s", "0"], False)
    redis_policy.check_command("CLIENT", ["list"], False)


@pytest.mark.parametrize(
    ("command", "args"),
    [
        ("FLUSHALL", []),
        ("flushdb", []),
        ("SHUTDOWN", []),
        ("CONFIG SET", ["a", "b"]),
        ("config", ["set", "a", "b"]),
        ("CONFIG", ["REWRITE"]),
        ("config", ["resetstat"]),
        ("DEBUG", ["OBJECT", "k"]),
        ("REPLICAOF", ["h", 1]),
        ("SLAVEOF", ["NO", "ONE"]),
        ("CLIENT KILL", ["id", 1]),
        ("SCRIPT", ["FLUSH"]),
        ("FUNCTION", ["flush"]),
        ("FUNCTION", ["DELETE", "lib"]),
        ("MODULE", ["LIST"]),
        ("ACL", ["SETUSER", "u"]),
        ("ACL", ["deluser", "u"]),
    ],
)
def test_destructive_commands_need_confirmation(command: str, args: list[Any]) -> None:
    with pytest.raises(ConfirmationRequiredError) as caught:
        redis_policy.check_command(command, args, confirm=False)
    assert caught.value.code == "confirmation_required"
    redis_policy.check_command(command, args, confirm=True)


def test_harmless_commands_pass() -> None:
    for command, args in [
        ("GET", ["k"]),
        ("CONFIG", ["GET", "maxmemory"]),
        ("INFO", []),
    ]:
        redis_policy.check_command(command, args, confirm=False)


def test_redis_results_convert_recursively_and_binary_safely() -> None:
    result = convert_result(
        [
            b"text",
            b"\xff\xfe",
            3,
            1.5,
            None,
            [b"nested", {b"k": b"v"}],
            {
                b"a",
            },
        ]
    )
    assert result[0] == "text"  # type: ignore[index]
    assert result[1] == {"base64": "//4=", "truncated": False}  # type: ignore[index]
    assert result[2:5] == [3, 1.5, None]  # type: ignore[index]
    assert result[5] == ["nested", {"k": "v"}]  # type: ignore[index]
    assert result[6] == ["a"]  # type: ignore[index]
    assert decode_bytes("héllo".encode()) == "héllo"


@pytest.mark.asyncio
async def test_redis_client_is_binary_pooled_and_reused() -> None:
    service = RedisService()
    first = service._get_client()
    assert service._get_client() is first
    pool = first.connection_pool
    assert pool.connection_kwargs.get("decode_responses") is False
    assert pool.max_connections == 5
    await service.close()
    assert service._client is None


@pytest.mark.asyncio
async def test_redis_response_error_is_422(monkeypatch: pytest.MonkeyPatch) -> None:
    from redis.exceptions import ResponseError

    service = RedisService()
    monkeypatch.setattr(
        service,
        "_raw_command",
        AsyncMock(side_effect=ResponseError("ERR unknown command")),
    )
    with pytest.raises(ServiceInputError, match="Redis error"):
        await service.query("NOPE", [], False)


# --- item 8: mongo ---------------------------------------------------------------


def test_sort_forms_are_converted_for_the_driver() -> None:
    assert build_sort({"a": 1, "b": -1}) == [("a", 1), ("b", -1)]
    assert build_sort([["a", 1], ["b", -1]]) == [("a", 1), ("b", -1)]
    assert build_sort(None) is None and build_sort({}) is None


def test_server_side_javascript_is_found_anywhere() -> None:
    bad: Any
    for bad in (
        {"$where": "x"},
        {"a": [{"b": {"$FUNCTION": {}}}]},
        {"$or": [{"$accumulator": 1}]},
    ):
        with pytest.raises(ServiceInputError):
            reject_server_side_javascript(bad)
    reject_server_side_javascript({"a": {"$gt": 1}, "b": [{"c": "$where"}]})


class _FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self.docs = docs
        self.calls: list[tuple[str, Any]] = []

    def sort(self, spec: Any) -> _FakeCursor:
        self.calls.append(("sort", spec))
        return self

    def skip(self, n: int) -> _FakeCursor:
        self.calls.append(("skip", n))
        return self

    def limit(self, n: int) -> _FakeCursor:
        self.calls.append(("limit", n))
        return self

    async def to_list(self) -> list[dict[str, Any]]:
        return self.docs


@pytest.mark.asyncio
async def test_mongo_find_sets_time_limit_sort_and_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = _FakeCursor([{"_id": i} for i in range(3)])
    collection = MagicMock()
    collection.find = MagicMock(return_value=cursor)
    client = {"d": {"c": collection}}
    service = MongoDBService()
    monkeypatch.setattr(service, "_get_client", lambda: client)
    params = MongoFindParams.model_validate(
        {"database": "d", "collection": "c", "sort": {"x": -1}, "limit": 2, "offset": 4}
    )
    result = await service.find(params)
    _, kwargs = collection.find.call_args
    assert kwargs["max_time_ms"] == service.timeout_ms
    assert ("sort", [("x", -1)]) in cursor.calls and ("limit", 3) in cursor.calls
    assert result.count == 2 and result.truncated and result.next_offset == 6


@pytest.mark.asyncio
async def test_mongo_count_sets_max_time(monkeypatch: pytest.MonkeyPatch) -> None:
    collection = MagicMock()
    collection.count_documents = AsyncMock(return_value=5)
    service = MongoDBService()
    monkeypatch.setattr(service, "_get_client", lambda: {"d": {"c": collection}})
    result = await service.count("d", "c", {"a": 1})
    assert result.result == 5
    assert (
        collection.count_documents.call_args.kwargs["maxTimeMS"] == service.timeout_ms
    )
    with pytest.raises(ServiceInputError):
        await service.count("d", "c", {"$where": "1"})


def test_mongo_client_is_created_once_with_timeouts() -> None:
    service = MongoDBService()
    first = service._get_client()
    assert service._get_client() is first
    assert mongodb_module.MongoDBService is MongoDBService


# --- item 9: qdrant --------------------------------------------------------------


@pytest.mark.asyncio
async def test_qdrant_scroll_forwards_offset_and_returns_next(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scroll = AsyncMock(
        return_value=([SimpleNamespace(id=5, payload={"a": 1}, vector=None)], 6)
    )
    service = QdrantService()
    monkeypatch.setattr(service, "_get_client", lambda: SimpleNamespace(scroll=scroll))
    params = QdrantScrollParams(collection="c", limit=1, offset="5")
    result = await service.scroll(params)
    assert scroll.call_args.kwargs["offset"] == 5  # digits become an int point id
    assert result.next_page_offset == "6" and result.result[0].id == "5"
    uuid_offset = "6f9619ff-8b86-d011-b42d-00c04fc964ff"
    await service.scroll(QdrantScrollParams(collection="c", offset=uuid_offset))
    assert scroll.call_args.kwargs["offset"] == uuid_offset
    await service.scroll(QdrantScrollParams(collection="c"))
    assert scroll.call_args.kwargs["offset"] is None


@pytest.mark.asyncio
async def test_qdrant_404_is_not_found_and_info_isolated_per_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QdrantService()
    missing = UnexpectedResponse(404, "Not found", b"", {})  # type: ignore[arg-type]
    fake = SimpleNamespace(
        get_collection=AsyncMock(side_effect=missing),
        collection_exists=AsyncMock(return_value=False),
    )
    monkeypatch.setattr(service, "_get_client", lambda: fake)
    with pytest.raises(ResourceNotFoundError):
        await service.collection_info("nope")
    with pytest.raises(ResourceNotFoundError):
        await service.delete_collection("nope")
    gate = asyncio.Semaphore(1)
    detail = await service._detail("nope", gate)
    assert detail.error == "Could not get details"


# --- item 10: neo4j ---------------------------------------------------------------


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self.consumed = False

    def keys(self) -> list[str]:
        return list(self._rows[0]) if self._rows else []

    def __aiter__(self) -> _FakeResult:
        self._iter = iter(self._rows)
        return self

    async def __anext__(self) -> Any:
        try:
            row = next(self._iter)
        except StopIteration:
            raise StopAsyncIteration from None
        return SimpleNamespace(data=lambda: row)

    async def consume(self) -> None:
        self.consumed = True


class _FakeTx:
    def __init__(self, result: _FakeResult, error: BaseException | None = None) -> None:
        self.result = result
        self.error = error
        self.committed = False
        self.rolled_back = False

    async def run(self, cypher: str, params: dict[str, Any]) -> _FakeResult:
        if self.error:
            raise self.error
        return self.result

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


class _FakeSession:
    def __init__(self, tx: _FakeTx) -> None:
        self.tx = tx
        self.begin_kwargs: dict[str, Any] = {}

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def begin_transaction(self, **kwargs: Any) -> _FakeTx:
        self.begin_kwargs = kwargs
        return self.tx

    async def execute_write(self, *_: Any, **__: Any) -> None:  # pragma: no cover
        raise AssertionError("execute_write auto-retries and must not be used")


def _neo4j(
    monkeypatch: pytest.MonkeyPatch, tx: _FakeTx
) -> tuple[Neo4jService, _FakeSession]:
    session = _FakeSession(tx)
    service = Neo4jService()
    monkeypatch.setattr(
        service, "_get_driver", lambda: SimpleNamespace(session=lambda: session)
    )
    return service, session


@pytest.mark.asyncio
async def test_neo4j_runs_one_explicit_transaction_with_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tx = _FakeTx(_FakeResult([{"n": i} for i in range(5)]))
    service, session = _neo4j(monkeypatch, tx)
    result = await service.run_cypher(Neo4jCypherParams(cypher="RETURN 1", limit=3))
    assert session.begin_kwargs == {"timeout": 10.0}
    assert tx.committed and tx.result.consumed and not tx.rolled_back
    assert result.count == 3 and result.truncated and result.columns == ["n"]


@pytest.mark.asyncio
async def test_neo4j_failures_roll_back_and_never_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from neo4j.exceptions import ClientError, TransientError

    tx = _FakeTx(
        _FakeResult([]), error=ClientError("Neo.ClientError.Statement.SyntaxError: bad")
    )
    service, _ = _neo4j(monkeypatch, tx)
    with pytest.raises(ServiceInputError, match="rejected the query"):
        await service.run_cypher(Neo4jCypherParams(cypher="RETRUN 1"))
    assert tx.rolled_back and not tx.committed
    transient = _FakeTx(
        _FakeResult([]), error=TransientError("Neo.TransientError.X: y")
    )
    service, _ = _neo4j(monkeypatch, transient)
    with pytest.raises(UpstreamError):
        await service.run_cypher(Neo4jCypherParams(cypher="RETURN 1"))
    assert transient.rolled_back


@pytest.mark.asyncio
async def test_neo4j_cancellation_rolls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    tx = _FakeTx(_FakeResult([]), error=asyncio.CancelledError())
    service, _ = _neo4j(monkeypatch, tx)
    with pytest.raises(asyncio.CancelledError):
        await service.run_cypher(Neo4jCypherParams(cypher="RETURN 1"))
    assert tx.rolled_back


# --- item 11: opensearch ------------------------------------------------------------


@pytest.mark.asyncio
async def test_opensearch_delete_404_and_no_call_for_protected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = OpenSearchService()
    indices = SimpleNamespace(delete=MagicMock(side_effect=NotFoundError(404, "x", {})))
    monkeypatch.setattr(
        service, "_get_client", lambda: SimpleNamespace(indices=indices)
    )
    with pytest.raises(ResourceNotFoundError):
        await service.delete_index("ih_test_missing")
    indices.delete.reset_mock()
    with pytest.raises(ProtectedResourceError):
        await service.delete_index(".kibana")
    indices.delete.assert_not_called()
    assert opensearch_module.OpenSearchService is OpenSearchService


# --- item 12: rustfs -----------------------------------------------------------------


def _s3(code: str) -> S3Error:
    return S3Error(MagicMock(), code, code, "r", "rid", "hid")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("op", "code", "expected"),
    [
        ("create", "BucketAlreadyOwnedByYou", ResourceConflictError),
        ("create", "BucketAlreadyExists", ResourceConflictError),
        ("create", "InvalidBucketName", ServiceInputError),
        ("create", "AccessDenied", UpstreamError),
        ("drop", "NoSuchBucket", ResourceNotFoundError),
        ("drop", "BucketNotEmpty", ResourceConflictError),
    ],
)
async def test_rustfs_s3_errors_are_mapped(
    monkeypatch: pytest.MonkeyPatch, op: str, code: str, expected: type[Exception]
) -> None:
    service = RustFSService()
    fake = SimpleNamespace(
        bucket_exists=MagicMock(return_value=False),
        make_bucket=MagicMock(side_effect=_s3(code)),
        remove_bucket=MagicMock(side_effect=_s3(code)),
    )
    monkeypatch.setattr(service, "_get_client", lambda: fake)
    action = service.create_bucket if op == "create" else service.drop_bucket
    with pytest.raises(expected):
        await action("ih-test-bucket")


def test_rustfs_client_has_timeouts_and_no_retries() -> None:
    service = RustFSService()
    client = service._get_client()
    assert service._get_client() is client
    pool = client._http
    assert pool.connection_pool_kw["retries"].total == 0
    assert pool.connection_pool_kw["timeout"].connect_timeout == (
        settings.service_request_timeout_seconds
    )


# --- item 5: lifecycle and timeouts -----------------------------------------------------


@pytest.mark.asyncio
async def test_close_all_closes_every_service(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[str] = []
    for name, service in SERVICES.items():

        async def close(name: str = name) -> None:
            closed.append(name)

        monkeypatch.setattr(service, "close", close)
    await close_all()
    assert sorted(closed) == sorted(SERVICES)


@pytest.mark.asyncio
async def test_upstream_maps_timeout_and_unknown_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = RedisService()
    with pytest.raises(UpstreamTimeoutError):
        async with service.upstream(0.05):
            await asyncio.sleep(1)
    with pytest.raises(UpstreamError) as caught:
        async with service.upstream():
            raise RuntimeError("secret detail password=hunter2")
    assert "hunter2" not in caught.value.message


# --- item 14: overview -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_overview_isolates_failures_and_caches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"n": 0}
    for name, service in SERVICES.items():
        status = SimpleNamespace(
            running=True,
            healthy=True,
            name=name,
            display_name=service.display_name,
            model_dump=lambda: {},
        )
        monkeypatch.setattr(
            service, "get_status", lambda status=status: _status(status)
        )

        async def metric(name: str = name) -> tuple[str, int]:
            calls["n"] += 1
            if name == "redis":
                raise RuntimeError("down")
            if name == "neo4j":
                await asyncio.sleep(10)
            return "things", 7

        monkeypatch.setattr(service, "overview_metric", metric)
    monkeypatch.setattr(overview, "PER_SERVICE_TIMEOUT_SECONDS", 0.05)
    clock = [0.0]
    cache = overview.OverviewCache(ttl=5, clock=lambda: clock[0])
    first = await cache.get()
    by_name = {s.name: s.metric.value for s in first.services}
    assert by_name["redis"] is None and by_name["neo4j"] is None
    assert by_name["postgres"] == 7 and len(first.services) == 7
    before = calls["n"]
    assert await cache.get() is first and calls["n"] == before
    clock[0] = 6.0
    assert await cache.get() is not first


def _status(base: Any) -> Any:
    from app.schemas import ServiceStatus

    return ServiceStatus(
        name=base.name,
        display_name=base.display_name,
        running=True,
        healthy=True,
    )


@pytest.mark.asyncio
async def test_overview_skips_metric_when_service_is_not_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas import ServiceStatus

    service = SERVICES["redis"]
    monkeypatch.setattr(
        service,
        "get_status",
        lambda: ServiceStatus(
            name="redis", display_name="Redis", running=False, healthy=False
        ),
    )
    metric = AsyncMock()
    monkeypatch.setattr(service, "overview_metric", metric)
    item = await overview._one("redis")
    assert item.metric.value is None
    metric.assert_not_awaited()


@pytest.mark.asyncio
async def test_rustfs_existing_bucket_is_a_conflict_even_if_the_server_says_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = RustFSService()
    fake = SimpleNamespace(
        bucket_exists=MagicMock(return_value=True), make_bucket=MagicMock()
    )
    monkeypatch.setattr(service, "_get_client", lambda: fake)
    with pytest.raises(ResourceConflictError):
        await service.create_bucket("ih-test-bucket")
    fake.make_bucket.assert_not_called()
