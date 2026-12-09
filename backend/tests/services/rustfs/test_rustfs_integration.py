"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from app.errors import ResourceConflictError, ResourceNotFoundError
from app.services.registry import close_all, rustfs
from app.services.rustfs.schemas import RustFSListObjectsParams

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


def unique(prefix: str = "ih_test_") -> str:
    return prefix + uuid.uuid4().hex[:10]


@pytest.mark.asyncio
async def test_rustfs_bucket_conflicts_and_object_listing() -> None:
    import asyncio
    import io

    name = unique("ih-test-").replace("_", "-")
    await rustfs.create_bucket(name)
    try:
        with pytest.raises(ResourceConflictError):
            await rustfs.create_bucket(name)
        client = rustfs._get_client()
        await asyncio.to_thread(
            client.put_object, name, "dir/a.txt", io.BytesIO(b"hello"), 5
        )
        with pytest.raises(ResourceConflictError, match="not empty"):
            await rustfs.drop_bucket(name)
        for extra in ("dir/b.txt", "dir/c.txt"):
            await asyncio.to_thread(client.put_object, name, extra, io.BytesIO(b"x"), 1)
        listed = await rustfs.list_objects(RustFSListObjectsParams(bucket=name))
        assert [o.name for o in listed.result] == [
            "dir/a.txt",
            "dir/b.txt",
            "dir/c.txt",
        ]
        page1 = await rustfs.list_objects(RustFSListObjectsParams(bucket=name, limit=2))
        assert page1.truncated and page1.next_cursor == "dir/b.txt"
        page2 = await rustfs.list_objects(
            RustFSListObjectsParams(
                bucket=name, limit=2, cursor=page1.next_cursor or ""
            )
        )
        assert [o.name for o in page2.result] == ["dir/c.txt"] and not page2.truncated
        stat = await rustfs.stat_object(name, "dir/a.txt")
        assert stat.result.size == 5
        with pytest.raises(ResourceNotFoundError):
            await rustfs.stat_object(name, "missing.txt")
        assert name in [b.name for b in (await rustfs.list_buckets()).result]
        for key in ("dir/a.txt", "dir/b.txt", "dir/c.txt"):
            await asyncio.to_thread(client.remove_object, name, key)
    finally:
        await rustfs.drop_bucket(name)
    with pytest.raises(ResourceNotFoundError):
        await rustfs.drop_bucket(name)
    with pytest.raises(ResourceNotFoundError):
        await rustfs.list_objects(RustFSListObjectsParams(bucket=name))
