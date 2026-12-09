"""Regression tests for the final code-review findings."""

import asyncio
import logging
import math
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import URL

from app.config import settings
from app.db import provision, session
from app.errors import ServiceInputError
from app.logging_config import configure_logging
from app.main import RequestIdMiddleware, RequestSizeLimitMiddleware
from app.schemas import MongoFindParams, ServiceStatus
from app.serialization import MAX_PAYLOAD_BYTES
from app.services import opensearch as opensearch_module
from app.services import redis_policy
from app.services.mongodb import MongoDBService
from app.services.opensearch import OpenSearchService, _summary
from app.services.qdrant import QdrantService
from app.services.redis import RedisService

SENTINEL = "s3ntinel-p4ssw0rd"  # pragma: allowlist secret


# --- 1: redis console uses a dedicated, always-closed connection ---------------


class _FakeConnection:
    instances: list[_FakeConnection] = []

    def __init__(self, **_kwargs: Any) -> None:
        self.disconnected = 0
        self.fail: BaseException | None = None
        _FakeConnection.instances.append(self)

    async def connect(self) -> None:
        return None

    async def send_command(self, *_parts: Any) -> None:
        if self.fail:
            raise self.fail

    async def read_response(self) -> Any:
        return b"OK"

    async def disconnect(self) -> None:
        self.disconnected += 1


@pytest.fixture
def fake_pool(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    _FakeConnection.instances = []
    service = RedisService()
    pool = service._get_client().connection_pool
    monkeypatch.setattr(pool, "connection_class", _FakeConnection)
    monkeypatch.setattr(
        pool, "get_connection", AsyncMock(side_effect=AssertionError("pool used"))
    )
    monkeypatch.setattr(pool, "release", AsyncMock(side_effect=AssertionError("pool")))
    yield service, pool


@pytest.mark.asyncio
async def test_redis_console_never_touches_the_shared_pool(fake_pool: Any) -> None:
    service, _pool = fake_pool
    assert await service._raw_command("PING") == b"OK"
    assert len(_FakeConnection.instances) == 1
    assert _FakeConnection.instances[0].disconnected == 1


@pytest.mark.asyncio
async def test_redis_console_connection_is_disconnected_on_error(
    fake_pool: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _pool = fake_pool
    monkeypatch.setattr(
        _FakeConnection, "send_command", AsyncMock(side_effect=OSError("boom"))
    )
    with pytest.raises(OSError):
        await service._raw_command("PING")
    assert _FakeConnection.instances[0].disconnected == 1


@pytest.mark.parametrize(
    ("command", "args"),
    [
        ("MULTI", []),
        ("exec", []),
        ("DISCARD", []),
        ("WATCH", ["k"]),
        ("UNWATCH", []),
        ("HELLO", [3]),
        ("RESET", []),
        ("CLIENT", ["REPLY", "OFF"]),
        ("client tracking", ["on"]),
    ],
)
def test_redis_policy_rejects_per_connection_state_commands(
    command: str, args: list[object]
) -> None:
    with pytest.raises(ServiceInputError, match="one-shot connection"):
        redis_policy.check_command(command, args, confirm=True)
    redis_policy.check_command("SELECT", [5], confirm=False)  # still allowed


# --- 2: no secrets in SQL logging --------------------------------------------------


def test_sqlalchemy_engine_logger_is_capped_even_at_debug() -> None:
    names = ("sqlalchemy", "sqlalchemy.engine", "alembic")
    before = {n: logging.getLogger(n).level for n in names}
    try:
        configure_logging("DEBUG")
        assert not logging.getLogger("sqlalchemy.engine").isEnabledFor(logging.INFO)
        assert logging.getLogger("sqlalchemy.engine").level >= logging.WARNING
    finally:
        configure_logging(settings.log_level)
        for n, level in before.items():
            logging.getLogger(n).setLevel(level)


def test_app_engine_hides_parameters() -> None:
    assert session.build_engine().sync_engine.hide_parameters is True


class _BrokenEngine:
    async def dispose(self) -> None:
        return None

    def connect(self) -> Any:
        raise OSError("unreachable")


@pytest.mark.asyncio
async def test_provisioning_engines_hide_parameters_and_log_no_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    kwargs_seen: list[dict[str, Any]] = []

    def fake_engine(*_args: Any, **kwargs: Any) -> _BrokenEngine:
        kwargs_seen.append(kwargs)
        return _BrokenEngine()

    monkeypatch.setattr(provision, "create_async_engine", fake_engine)
    url = URL.create("postgresql+asyncpg", "u", SENTINEL, "127.0.0.1", 5432, "d")
    caplog.set_level(logging.DEBUG)
    with pytest.raises(provision.ProvisionError):
        await provision.verify_login(url, "migrator", 1.0)
    with pytest.raises(provision.ProvisionError):
        await provision.wait_for_database(settings, 0.0, interval=0.0)
    with pytest.raises(OSError):
        await provision.provision(settings)
    assert kwargs_seen and all(k.get("hide_parameters") is True for k in kwargs_seen)
    for record in caplog.records:
        blob = f"{record.getMessage()} {record.args} {record.__dict__}"
        assert SENTINEL not in blob


@pytest.mark.asyncio
async def test_create_role_never_logs_the_password(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conn = MagicMock()
    exists = MagicMock()
    exists.scalar.return_value = None
    built = MagicMock()
    built.scalar_one.return_value = f"CREATE ROLE r PASSWORD '{SENTINEL}'"
    conn.execute = AsyncMock(side_effect=[exists, built])
    conn.exec_driver_sql = AsyncMock()
    caplog.set_level(logging.DEBUG)
    await provision.create_role_if_missing(conn, "r", SecretStr(SENTINEL))
    for record in caplog.records:
        assert SENTINEL not in f"{record.getMessage()} {record.args}"


def test_alembic_env_engine_hides_parameters() -> None:
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "alembic" / "env.py").read_text()
    assert "create_async_engine(settings.migrator_db_url, hide_parameters=True)" in text


def test_reset_hint_names_the_real_command() -> None:
    from pathlib import Path

    text = Path(provision.__file__).read_text()
    assert "make clean-hard" not in text
    assert "make reset CONFIRM=infra-hub" in text


# --- 4: redis get_info offloads the blocking Docker call ---------------------------


@pytest.mark.asyncio
async def test_redis_get_info_offloads_get_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = RedisService()
    client = MagicMock()
    client.info = AsyncMock(return_value={})
    client.dbsize = AsyncMock(return_value=0)
    monkeypatch.setattr(service, "_get_client", lambda: client)
    status = ServiceStatus(
        name="redis", display_name="Redis", running=True, healthy=True
    )
    offloaded: list[Any] = []

    async def fake_to_thread(func: Any, *args: Any, **kwargs: Any) -> Any:
        offloaded.append(func)
        return status

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)
    monkeypatch.setattr(
        service, "get_status", MagicMock(side_effect=AssertionError("sync call"))
    )
    await service.get_info()
    assert offloaded == [service.get_status]


# --- 5: mongo pages always advance -------------------------------------------------


class _Cursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self.docs = docs

    def skip(self, _n: int) -> _Cursor:
        return self

    def limit(self, _n: int) -> _Cursor:
        return self

    async def to_list(self) -> list[dict[str, Any]]:
        return self.docs


@pytest.mark.asyncio
async def test_mongo_oversized_first_document_becomes_a_placeholder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    huge = {"_id": 7, "blob": "x" * (MAX_PAYLOAD_BYTES + 10)}
    collection = MagicMock()
    collection.find = MagicMock(return_value=_Cursor([huge, {"_id": 8}, {"_id": 9}]))
    service = MongoDBService()
    monkeypatch.setattr(service, "_get_client", lambda: {"d": {"c": collection}})
    params = MongoFindParams.model_validate(
        {"database": "d", "collection": "c", "limit": 2, "offset": 4}
    )
    result = await service.find(params)
    assert result.result[0] == {
        "_id": "7",
        "_infra_hub_omitted": "Document larger than 2 MiB",
    }
    assert result.count == 2
    assert result.next_offset == 6 and result.next_offset > params.offset


# --- 6: chunked oversize bodies are 413, not 400 -----------------------------------


def test_chunked_oversized_body_is_413() -> None:
    app = FastAPI()
    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(RequestIdMiddleware)

    @app.post("/mutation")
    async def mutation(payload: dict[str, Any]) -> dict[str, bool]:
        return {"ok": True}

    def chunks() -> Iterator[bytes]:
        yield b'{"a": "'
        for _ in range(settings.max_request_body_bytes // 65536 + 2):
            yield b"x" * 65536
        yield b'"}'

    response = TestClient(app).post(
        "/mutation", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"
    small = TestClient(app).post("/mutation", json={"a": 1})
    assert small.status_code == 200


# --- 8: qdrant timeout never truncates to zero -------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [0.2, 0.5, 1.0, 2.5])
async def test_qdrant_client_timeout_is_at_least_one_second(
    monkeypatch: pytest.MonkeyPatch, seconds: float
) -> None:
    monkeypatch.setattr(settings, "service_request_timeout_seconds", seconds)
    captured: dict[str, Any] = {}

    def fake_client(**kwargs: Any) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("app.services.qdrant.AsyncQdrantClient", fake_client)
    QdrantService()._get_client()
    assert captured["timeout"] == max(1, math.ceil(seconds))


# --- 9: opensearch totals are real, not capped -------------------------------------


@pytest.mark.asyncio
async def test_opensearch_reports_true_totals_when_truncated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    total = opensearch_module.MAX_INDICES + 25
    rows = [_summary({"index": f"idx{i:04d}", "docs.count": "1"}) for i in range(total)]
    service = OpenSearchService()
    monkeypatch.setattr(service, "_indices", AsyncMock(return_value=rows))
    monkeypatch.setattr(service, "_call", AsyncMock(return_value={}))
    monkeypatch.setattr(
        service,
        "get_status",
        lambda: ServiceStatus(
            name="opensearch", display_name="OpenSearch", running=True, healthy=True
        ),
    )
    listed = await service.list_indices()
    assert listed.count == total and listed.truncated
    assert len(listed.result) == opensearch_module.MAX_INDICES
    info = await service.get_info()
    assert info.total_indices == total and info.indices_truncated
    assert isinstance(SimpleNamespace, type)
