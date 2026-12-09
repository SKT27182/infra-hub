"""Adapter unit tests with fake drivers (no live services needed)."""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.errors import UpstreamError, UpstreamTimeoutError
from app.services import overview
from app.services.redis import RedisService
from app.services.registry import SERVICES, close_all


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
