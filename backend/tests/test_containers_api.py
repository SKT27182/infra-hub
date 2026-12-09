"""Container listing/health, logs and info timeout behaviour."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.auth import security as auth
from app.config import settings
from app.db.models import User
from app.db.session import get_session
from app.errors import ResourceNotFoundError
from app.infra_docker import DockerClient
from app.main import create_app
from app.services.registry import SERVICES, redis


class FakeContainer:
    def __init__(
        self,
        name: str,
        status: str,
        health: str | None = None,
        image_tags_raises: bool = True,
    ) -> None:
        self.name = name
        self.status = status
        self.short_id = f"id-{name}"
        self.labels = {"com.docker.compose.service": name, "other": "x"}
        state: dict[str, Any] = {"Status": status}
        if health:
            state["Health"] = {"Status": health}
        self.attrs = {
            "State": state,
            "Created": "2026-01-01T00:00:00Z",
            "Config": {"Image": f"example/{name}:1@sha256:abc"},
            "NetworkSettings": {"Ports": {"6379/tcp": None}},
        }
        self._raises = image_tags_raises

    @property
    def image(self) -> Any:
        raise AssertionError("container.image makes an extra API call; use attrs")


def make_client() -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_session] = lambda: AsyncMock()
    app.dependency_overrides[auth.get_current_user] = lambda: User(
        id=1,
        email="a@example.com",
        name="A",
        password_hash="h",
        is_active=True,
        token_version=0,
    )
    return TestClient(app)


def install(monkeypatch: pytest.MonkeyPatch, containers: list[FakeContainer]) -> None:
    monkeypatch.setattr(
        DockerClient, "list_containers", classmethod(lambda cls, all=True: containers)
    )


def test_container_list_uses_config_image_not_the_image_object(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, [FakeContainer("infra-redis", "running", "healthy")])
    body = make_client().get("/api/v2/containers").json()
    assert body[0]["image"] == "example/infra-redis:1@sha256:abc"
    assert body[0]["labels"] == {"com.docker.compose.service": "infra-redis"}
    assert body[0]["ports"] == ["6379/tcp"]


def test_stopped_admin_uis_do_not_make_the_stack_unhealthy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(
        monkeypatch,
        [
            FakeContainer("infra-redis", "running", "healthy"),
            FakeContainer(settings.pgadmin_container_name, "created"),
            FakeContainer(settings.redisinsight_container_name, "exited"),
        ],
    )
    body = make_client().get("/api/v2/containers/health").json()
    assert body["status"] == "healthy"
    assert [c["name"] for c in body["containers"]] == ["infra-redis"]
    assert {c["name"] for c in body["on_demand"]} == {
        settings.pgadmin_container_name,
        settings.redisinsight_container_name,
    }


def test_running_admin_ui_counts_and_unhealthy_core_still_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(
        monkeypatch,
        [
            FakeContainer("infra-redis", "running", "unhealthy"),
            FakeContainer(settings.pgadmin_container_name, "running", "healthy"),
        ],
    )
    body = make_client().get("/api/v2/containers/health").json()
    assert body["status"] == "unhealthy"
    assert len(body["containers"]) == 2 and body["on_demand"] == []


def test_logs_decode_with_replacement_and_missing_container_is_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    container = MagicMock()
    container.logs.return_value = b"ok \xff\xfe bytes"
    monkeypatch.setattr(
        DockerClient, "get_container", classmethod(lambda cls, name: container)
    )
    assert "�" in DockerClient.get_container_logs("infra-redis", tail=5)  # type: ignore[operator]
    body = make_client().get("/api/v2/services/redis/logs?tail=5").json()
    assert body["lines"] == 1 and "�" in body["logs"]
    monkeypatch.setattr(
        DockerClient, "get_container", classmethod(lambda cls, name: None)
    )
    response = make_client().get("/api/v2/services/redis/logs")
    assert response.status_code == 404
    assert make_client().get("/api/v2/services/redis/logs?tail=5000").status_code == 422


def test_hanging_service_info_is_504_not_a_hang(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hang() -> None:
        await asyncio.sleep(30)

    monkeypatch.setattr(redis, "get_info", hang)
    monkeypatch.setattr("app.routers.services.INFO_TIMEOUT_MULTIPLIER", 0.02)
    response = make_client().get("/api/v2/services/redis/info")
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "operation_timeout"


def test_info_response_is_wrapped_with_the_service_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas import AdminAccess, ServiceStatus
    from app.services.redis.schemas import RedisConnection, RedisInfo, RedisMemory

    info = RedisInfo(
        status=ServiceStatus(
            name="redis", display_name="Redis", running=True, healthy=True
        ),
        admin_access=AdminAccess(url="http://x", instructions=[]),
        connection=RedisConnection(url="redis://x", host="x", port=1),
        memory=RedisMemory(used="1M", peak=None),
        total_keys=3,
        connected_clients=1,
        blocked_clients=0,
        redis_version="8",
        uptime_seconds=5,
    )
    monkeypatch.setattr(redis, "get_info", AsyncMock(return_value=info))
    body = make_client().get("/api/v2/services/redis/info").json()
    assert body["name"] == "redis" and body["info"]["total_keys"] == 3


def test_missing_service_primary_container_maps_to_404_not_500(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def action(_: str) -> list[dict[str, Any]]:
        raise ResourceNotFoundError("Redis container not found")

    monkeypatch.setattr(SERVICES["redis"], "action", action)
    response = make_client().post("/api/v2/services/redis/restart")
    assert response.status_code == 404
