"""Cheap per-service overview for the dashboard (concurrent, cached)."""

import asyncio
import logging
import time
from collections.abc import Callable

from app.schemas import OverviewMetric, ServiceOverview, ServicesOverviewResponse

from .registry import SERVICES

logger = logging.getLogger(__name__)

PER_SERVICE_TIMEOUT_SECONDS = 3.0
CACHE_TTL_SECONDS = 5.0

METRIC_LABELS = {
    "postgres": "databases",
    "redis": "keys",
    "mongodb": "databases",
    "qdrant": "collections",
    "rustfs": "buckets",
    "neo4j": "nodes",
    "opensearch": "indices",
}


class OverviewCache:
    """Tiny in-process TTL cache so dashboard polling does not hammer services."""

    def __init__(
        self,
        ttl: float = CACHE_TTL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl = ttl
        self._clock = clock
        self._value: ServicesOverviewResponse | None = None
        self._stamp = 0.0
        self._lock = asyncio.Lock()

    def clear(self) -> None:
        self._value = None

    async def get(self) -> ServicesOverviewResponse:
        async with self._lock:
            now = self._clock()
            if self._value is not None and now - self._stamp < self._ttl:
                return self._value
            self._value = await build_overview()
            self._stamp = self._clock()
            return self._value


async def _one(name: str) -> ServiceOverview:
    service = SERVICES[name]
    status = await asyncio.to_thread(service.get_status)
    label = METRIC_LABELS[name]
    value: int | None = None
    if status.running:
        try:
            async with asyncio.timeout(PER_SERVICE_TIMEOUT_SECONDS):
                label, value = await service.overview_metric()
        except (
            Exception
        ) as exc:  # noqa: BLE001 - one failing service must not fail the overview
            logger.warning(
                "Overview metric for %s failed (%s)", name, type(exc).__name__
            )
    return ServiceOverview(
        name=name,
        display_name=service.display_name,
        status=status,
        metric=OverviewMetric(label=label, value=value),
        version=await asyncio.to_thread(service.image_version),
        connection_url=service.connection_url,
    )


async def build_overview() -> ServicesOverviewResponse:
    """Gather status and one cheap metric per service, concurrently."""
    results = await asyncio.gather(*(_one(name) for name in SERVICES))
    return ServicesOverviewResponse(services=list(results))


overview_cache = OverviewCache()
