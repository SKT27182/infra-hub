"""JSON logging, request context, health probes and Docker resilience."""

import asyncio
import json
import logging
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import docker
import pytest
from docker.errors import DockerException
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import __version__
from app.auth import security as auth
from app.config import settings
from app.db.models import User
from app.db.session import get_session
from app.errors import UpstreamError
from app.infra_docker import DockerClient
from app.logging_config import HANDLER_MARKER, configure_logging, request_id_var
from app.main import create_app
from app.routers import health
from app.services.postgres import PostgresService


@pytest.fixture
def json_logs(capsys: pytest.CaptureFixture[str]) -> Iterator[Any]:
    """Configure JSON logging on the captured stdout and yield a line parser."""
    root = logging.getLogger()
    before = list(root.handlers)
    configure_logging("INFO")

    def lines() -> list[dict[str, Any]]:
        out = capsys.readouterr().out
        return [json.loads(line) for line in out.splitlines() if line.strip()]

    yield lines
    for handler in list(root.handlers):
        if getattr(handler, HANDLER_MARKER, False) and handler not in before:
            root.removeHandler(handler)


@pytest.fixture(autouse=True)
def fresh_docker_client() -> Iterator[None]:
    DockerClient._client = None
    DockerClient._last_failure = None
    yield
    DockerClient._client = None
    DockerClient._last_failure = None


def user() -> User:
    return User(
        id=7,
        email="admin@example.com",
        name="Admin",
        password_hash="h",
        is_active=True,
        token_version=0,
    )


def make_client(config: Any = settings, authenticated: bool = False) -> TestClient:
    app = create_app(config)
    app.dependency_overrides[get_session] = lambda: AsyncMock()
    if authenticated:
        app.dependency_overrides[auth.get_current_user] = user
    return TestClient(app)


def test_json_line_has_required_fields_and_request_id(json_logs: Any) -> None:
    token = request_id_var.set("req-123")
    try:
        logging.getLogger("tests.sample").info("hello world", extra={"answer": 42})
    finally:
        request_id_var.reset(token)
    logging.getLogger("tests.sample").info("no request")
    first, second = json_logs()
    assert first["message"] == "hello world"
    assert first["level"] == "INFO"
    assert first["logger"] == "tests.sample"
    assert first["request_id"] == "req-123"
    assert first["answer"] == 42
    assert first["timestamp"].endswith("Z") and "T" in first["timestamp"]
    assert "request_id" not in second
    assert "levelname" not in first and "name" not in first


def test_exceptions_are_structured_fields(json_logs: Any) -> None:
    logger = logging.getLogger("tests.errors")
    try:
        raise ValueError("first-party detail")
    except ValueError:
        logger.exception("operation failed")
    try:
        raise OperationalError("SELECT secret", {"p": "sentinel-param"}, Exception("x"))
    except OperationalError:
        logger.exception("driver failed")
    plain, driver = json_logs()
    assert plain["message"] == "operation failed"
    assert plain["exc_type"] == "ValueError"
    assert plain["exc_message"] == "first-party detail"
    assert isinstance(plain["stack"], list) and plain["stack"]
    assert "Traceback" not in json.dumps(plain)
    assert driver["exc_type"] == "OperationalError"
    assert driver["exc_message"] == "(message withheld)"
    assert "sentinel-param" not in json.dumps(driver)
    assert "exc_info" not in plain


def test_configure_logging_is_idempotent(json_logs: Any) -> None:
    configure_logging("INFO")
    configure_logging("DEBUG")
    ours = [
        h for h in logging.getLogger().handlers if getattr(h, HANDLER_MARKER, False)
    ]
    assert len(ours) == 1
    assert logging.getLogger().level == logging.DEBUG
    assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING  # capped
    configure_logging("INFO")
    assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING
    assert logging.getLogger("uvicorn").propagate is True
    assert logging.getLogger("uvicorn").handlers == []
    assert logging.getLogger("httpx").level >= logging.WARNING


def test_access_log_has_no_query_string_and_carries_request_id(json_logs: Any) -> None:
    client = make_client()
    response = client.get("/api/v2/health/live?email=a@b.co&token=sentinel-query")
    access = [line for line in json_logs() if line["logger"] == "infra_hub.access"]
    assert len(access) == 1
    record = access[0]
    assert record["method"] == "GET"
    assert record["path"] == "/api/v2/health/live"
    assert record["status"] == 200
    assert isinstance(record["duration_ms"], int | float)
    assert record["request_id"] == response.headers["x-request-id"]
    assert record["client"]
    assert "sentinel-query" not in json.dumps(record)


def secret_values() -> list[str]:
    values = [
        settings.jwt_secret,
        settings.initial_admin_secret,
        settings.postgres_password,
        settings.redis_password,
        settings.mongo_password,
        settings.rustfs_secret_key,
        settings.neo4j_password,
        settings.qdrant_api_key,
        settings.infra_hub_db_app_password,
        settings.migrator_password,
    ]
    return [v.get_secret_value() for v in values]


@pytest.mark.asyncio
async def test_secrets_do_not_appear_in_logs(
    json_logs: Any,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    password = settings.postgres_password.get_secret_value()
    leaky = AsyncMock(side_effect=Exception(f"connect failed password={password}"))
    monkeypatch.setattr("app.services.postgres.adapter.asyncpg.connect", leaky)
    with pytest.raises(UpstreamError):
        await PostgresService().query("SELECT 'sentinel-query-text'")

    from app.auth import user_db

    monkeypatch.setattr(user_db, "get_by_email", AsyncMock(return_value=None))
    client = make_client()
    failed = client.post(
        "/api/v2/auth/login",
        json={"email": "ghost@example.com", "password": "sentinel-login-password"},
    )
    assert failed.status_code == 401

    def docker_down(**_: object) -> None:
        raise DockerException("daemon unreachable password=" + password)

    monkeypatch.setattr(docker, "from_env", docker_down)
    with make_client(authenticated=True) as started:  # runs startup + shutdown
        assert started.get("/api/v2/containers").status_code == 503

    output = json.dumps(json_logs())
    assert "Postgres connection failed (Exception)" in output  # logs were captured
    assert "Docker daemon unreachable" in output
    for secret in [*secret_values(), "sentinel-query-text", "sentinel-login-password"]:
        assert secret not in output
    assert "ghost@example.com" not in output  # login emails are DEBUG-only
    assert capsys.readouterr().out == ""


def test_live_is_public_and_reports_the_package_version() -> None:
    body = make_client().get("/api/v2/health/live").json()
    assert body == {"status": "ok", "version": __version__}
    assert __version__ != "0.0.0"


def stub_checks(monkeypatch: pytest.MonkeyPatch, **outcomes: str) -> None:
    def make(outcome: str) -> Any:
        async def check() -> None:
            if outcome == "fail":
                raise OSError("down")
            if outcome == "hang":
                await asyncio.sleep(10)

        return check

    monkeypatch.setattr(
        health, "READINESS_CHECKS", {k: make(v) for k, v in outcomes.items()}
    )


def test_ready_ok_is_public_200(monkeypatch: pytest.MonkeyPatch) -> None:
    stub_checks(monkeypatch, database="ok", docker="ok")
    response = make_client().get("/api/v2/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "docker": "ok"},
    }


@pytest.mark.parametrize(
    ("database", "docker_state", "expected"),
    [
        ("fail", "ok", {"database": "fail", "docker": "ok"}),
        ("ok", "fail", {"database": "ok", "docker": "fail"}),
        ("hang", "ok", {"database": "fail", "docker": "ok"}),
        ("ok", "hang", {"database": "ok", "docker": "fail"}),
    ],
)
def test_ready_reports_failures_and_timeouts_with_503(
    monkeypatch: pytest.MonkeyPatch,
    database: str,
    docker_state: str,
    expected: dict[str, str],
) -> None:
    monkeypatch.setattr(health, "READY_CHECK_TIMEOUT_SECONDS", 0.05)
    stub_checks(monkeypatch, database=database, docker=docker_state)
    response = make_client().get("/api/v2/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "checks": expected}


@pytest.mark.asyncio
async def test_real_checks_use_engine_and_docker_ping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ping = MagicMock()
    monkeypatch.setattr(DockerClient, "ping", classmethod(lambda cls: ping()))
    await health.check_docker()
    ping.assert_called_once()

    class Conn:
        async def __aenter__(self) -> Conn:
            return self

        async def __aexit__(self, *_: object) -> None:
            return None

        execute = AsyncMock()

    class Engine:
        def connect(self) -> Conn:
            return Conn()

    monkeypatch.setattr(health, "get_engine", lambda: Engine())
    await health.check_database()
    assert "SELECT 1" in str(Conn.execute.await_args.args[0])  # type: ignore[union-attr]


def test_app_starts_and_serves_while_docker_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"count": 0}

    def docker_down(**_: object) -> None:
        calls["count"] += 1
        raise DockerException("no daemon")

    monkeypatch.setattr(docker, "from_env", docker_down)
    with make_client(authenticated=True) as client:
        assert calls["count"] == 0  # lazy: startup does not touch Docker
        assert client.get("/api/v2/health/live").status_code == 200
        listing = client.get("/api/v2/services")
        assert listing.status_code == 200
        body = listing.json()
        assert body["total"] == 7 and body["healthy"] == 0
        assert {s["status"] for s in body["services"]} == {"docker_unavailable"}
        assert all(not s["running"] and not s["healthy"] for s in body["services"])
        assert calls["count"] >= 1


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v2/containers"),
        ("get", "/api/v2/containers/infra"),
        ("get", "/api/v2/containers/health"),
        ("post", "/api/v2/containers/infra-redis/start"),
        ("get", "/api/v2/services/redis/logs"),
        ("post", "/api/v2/services/redis/start"),
    ],
)
def test_docker_backed_endpoints_return_503_envelope(
    monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    def docker_down(**_: object) -> None:
        raise DockerException("no daemon")

    monkeypatch.setattr(docker, "from_env", docker_down)
    client = make_client(authenticated=True)
    response = client.request(method, path)
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "service_unavailable"
    assert error["message"] == "Docker is unavailable"
    assert error["request_id"] == response.headers["x-request-id"]


def test_docker_reconnects_after_the_daemon_returns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = {"up": False}

    class FakeClient:
        def ping(self) -> bool:
            return True

        def close(self) -> None:
            return None

    def from_env(**_: object) -> FakeClient:
        if not state["up"]:
            raise DockerException("no daemon")
        return FakeClient()

    monkeypatch.setattr(docker, "from_env", from_env)
    with pytest.raises(Exception, match="Docker is unavailable"):
        DockerClient.ping()
    state["up"] = True
    DockerClient._last_failure = None  # skip the retry backoff window
    DockerClient.ping()
    assert DockerClient._client is not None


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
