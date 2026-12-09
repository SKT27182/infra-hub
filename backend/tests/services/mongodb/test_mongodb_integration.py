"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from app.errors import ProtectedResourceError, ResourceNotFoundError, ServiceInputError
from app.services.mongodb.schemas import MongoFindParams
from app.services.registry import close_all, mongodb

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


def unique(prefix: str = "ih_test_") -> str:
    return prefix + uuid.uuid4().hex[:10]


@pytest.mark.asyncio
async def test_mongo_find_sort_count_and_drop() -> None:
    name = unique()
    collection = mongodb._get_client()[name]["c"]
    await collection.insert_many([{"n": i, "g": i % 2} for i in range(10)])
    try:
        params = MongoFindParams.model_validate(
            {
                "database": name,
                "collection": "c",
                "filter": {"g": 0},
                "sort": {"n": -1},
                "limit": 2,
                "projection": {"_id": 0, "n": 1},
            }
        )
        page = await mongodb.find(params)
        assert [d["n"] for d in page.result] == [8, 6] and page.truncated
        assert page.next_offset == 2
        as_list = params.model_copy(update={"sort": [("n", 1)], "offset": 2})
        second = await mongodb.find(as_list)
        assert [d["n"] for d in second.result] == [4, 6]
        assert (await mongodb.count(name, "c", {"g": 1})).result == 5
        with pytest.raises(ServiceInputError):
            await mongodb.find(params.model_copy(update={"filter": {"$where": "1"}}))
        assert name in (await mongodb.list_databases()).result
        assert (await mongodb.list_collections(name)).result == ["c"]
    finally:
        await mongodb.drop_database(name)
    with pytest.raises(ResourceNotFoundError):
        await mongodb.drop_database(name)


@pytest.mark.asyncio
async def test_mongo_system_databases_are_protected() -> None:
    for name in ("admin", "config", "local"):
        with pytest.raises(ProtectedResourceError):
            await mongodb.drop_database(name)
