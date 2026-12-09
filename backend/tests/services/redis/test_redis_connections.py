"""Redis behaviour tests with fake drivers."""

import asyncio
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.errors import ServiceInputError
from app.schemas import ServiceStatus
from app.services.redis import RedisService
from app.services.redis import policy as redis_policy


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
