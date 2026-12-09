"""Info and overview integration tests against the running dev services."""

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from app.services.registry import (
    close_all,
    mongodb,
    neo4j,
    opensearch,
    postgres,
    qdrant,
    redis,
    rustfs,
)

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


@pytest.mark.asyncio
async def test_info_and_overview_metrics_work_for_every_service() -> None:
    from app.services.overview import build_overview

    overview = await build_overview()
    values = {s.name: s.metric.value for s in overview.services}
    assert all(isinstance(v, int) for v in values.values()), values
    for service in (postgres, redis, mongodb, qdrant, rustfs, neo4j, opensearch):
        info = await service.get_info()
        assert info.status.running
