"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from app.errors import ProtectedResourceError, ResourceNotFoundError
from app.services.opensearch.schemas import OpenSearchSearchParams
from app.services.registry import close_all, opensearch

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


def unique(prefix: str = "ih_test_") -> str:
    return prefix + uuid.uuid4().hex[:10]


@pytest.mark.asyncio
async def test_opensearch_search_delete_and_protections() -> None:
    import asyncio

    name = unique()
    client = opensearch._get_client()
    await asyncio.to_thread(
        client.index,
        index=name,
        id="1",
        body={"content": "hello infra hub"},
        refresh=True,
    )
    try:
        by_text = await opensearch.search(
            OpenSearchSearchParams(index=name, query="hello")
        )
        assert by_text.count == 1
        by_body = await opensearch.search(
            OpenSearchSearchParams(
                index=name, body={"query": {"match_all": {}}, "size": 5000}
            )
        )
        assert by_body.count == 1
        assert (await opensearch.index_info(name)).result.name == name
        assert name in [i.name for i in (await opensearch.list_indices()).result]
        for protected in (".kibana", "_all", "*", "ih_test_*", "a,b"):
            with pytest.raises(ProtectedResourceError):
                await opensearch.delete_index(protected)
        assert await asyncio.to_thread(client.indices.exists, index=name)
    finally:
        await opensearch.delete_index(name)
    with pytest.raises(ResourceNotFoundError):
        await opensearch.delete_index(name)
    with pytest.raises(ResourceNotFoundError):
        await opensearch.index_info(name)
    with pytest.raises(ResourceNotFoundError):
        await opensearch.search(OpenSearchSearchParams(index=name, query="x"))
