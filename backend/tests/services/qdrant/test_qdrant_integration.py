"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from app.errors import ResourceNotFoundError
from app.services.qdrant.schemas import QdrantScrollParams, QdrantSearchParams
from app.services.registry import close_all, qdrant

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


def unique(prefix: str = "ih_test_") -> str:
    return prefix + uuid.uuid4().hex[:10]


@pytest.mark.asyncio
async def test_qdrant_scroll_paginates_search_and_delete() -> None:
    from qdrant_client.models import Distance, PointStruct, VectorParams

    name = unique()
    client = qdrant._get_client()
    await client.create_collection(
        name, vectors_config=VectorParams(size=3, distance=Distance.COSINE)
    )
    try:
        await client.upsert(
            name,
            [
                PointStruct(id=i, vector=[1.0, float(i), 0.0], payload={"i": i})
                for i in range(1, 6)
            ],
            wait=True,
        )
        first = await qdrant.scroll(QdrantScrollParams(collection=name, limit=2))
        assert first.count == 2 and first.next_page_offset is not None
        second = await qdrant.scroll(
            QdrantScrollParams(collection=name, limit=2, offset=first.next_page_offset)
        )
        ids = [p.id for p in first.result] + [p.id for p in second.result]
        assert len(set(ids)) == 4  # no overlap between pages
        third = await qdrant.scroll(
            QdrantScrollParams(collection=name, limit=2, offset=second.next_page_offset)
        )
        assert third.count == 1 and third.next_page_offset is None
        found = await qdrant.search(
            QdrantSearchParams(collection=name, vector=[1.0, 5.0, 0.0], limit=2)
        )
        assert found.count == 2 and found.result[0].id == "5"
        assert (await qdrant.collection_info(name)).result.points_count == 5
        assert name in (await qdrant.list_collections()).result
        info = await qdrant.get_info()
        assert any(c.name == name and c.points == 5 for c in info.collections)
    finally:
        await qdrant.delete_collection(name)
    with pytest.raises(ResourceNotFoundError):
        await qdrant.delete_collection(name)
    with pytest.raises(ResourceNotFoundError):
        await qdrant.collection_info(name)
