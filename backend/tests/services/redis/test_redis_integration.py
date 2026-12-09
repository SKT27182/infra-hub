"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from app.errors import ConfirmationRequiredError, ServiceInputError
from app.services.registry import close_all, redis

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


def unique(prefix: str = "ih_test_") -> str:
    return prefix + uuid.uuid4().hex[:10]


@pytest.mark.asyncio
async def test_redis_binary_values_and_result_shapes() -> None:
    key = unique("ih_test:")
    client = redis._get_client()
    try:
        await client.set(key + ":bin", b"\xff\xfe\x00")
        await client.set(key + ":txt", "héllo")
        await client.hset(key + ":h", mapping={"f": "v", "n": "1"})
        await client.rpush(key + ":l", "a", "b")
        binary = await redis.query("GET", [key + ":bin"], False)
        assert binary.result == {"base64": "//4A", "truncated": False}
        assert (await redis.query("GET", [key + ":txt"], False)).result == "héllo"
        assert (await redis.query("HGETALL", [key + ":h"], False)).result == {
            "f": "v",
            "n": "1",
        }
        assert (await redis.query("LRANGE", [key + ":l", 0, -1], False)).result == [
            "a",
            "b",
        ]
        assert (await redis.query("INCR", [key + ":n"], False)).result == 1
        assert (await redis.query("GET", [key + ":absent"], False)).result is None
        assert (
            await redis.query("CONFIG GET", ["maxmemory"], False)
        ).result is not None
        with pytest.raises(ServiceInputError, match="Redis error"):
            await redis.query("INCR", [key + ":txt"], False)
    finally:
        await client.delete(*[f"{key}:{s}" for s in ("bin", "txt", "h", "l", "n")])


@pytest.mark.asyncio
async def test_redis_console_select_does_not_poison_the_shared_pool() -> None:
    key = unique("ih_test:")
    client = redis._get_client()
    try:
        await client.set(key, "v")
        for _ in range(3):  # several pooled calls so any reused connection is hit
            await redis.query("SELECT", [5], False)
            name, keys = await redis.overview_metric()
            assert name == "keys" and keys >= 1  # still db0's count
            assert await client.get(key) == b"v"
    finally:
        await client.delete(key)


@pytest.mark.asyncio
async def test_redis_blocking_and_destructive_commands_are_stopped() -> None:
    with pytest.raises(ServiceInputError):
        await redis.query("BLPOP", ["ih_test:never", 0], False)
    with pytest.raises(ServiceInputError):
        await redis.query("SUBSCRIBE", ["ch"], True)
    with pytest.raises(ConfirmationRequiredError):
        await redis.query("FLUSHDB", [], False)
    with pytest.raises(ConfirmationRequiredError):
        await redis.query("config", ["set", "maxmemory", "0"], False)
    assert (await redis.query("PING", [], False)).result == "PONG"
