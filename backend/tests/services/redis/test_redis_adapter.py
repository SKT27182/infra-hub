"""Adapter unit tests with fake drivers (no live services needed)."""

from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.errors import ConfirmationRequiredError, ServiceInputError
from app.serialization import decode_bytes
from app.services.redis import RedisService
from app.services.redis import policy as redis_policy
from app.services.redis.adapter import convert_result


@pytest.mark.parametrize(
    "command",
    [
        "MONITOR",
        "subscribe",
        "PSUBSCRIBE",
        "SSUBSCRIBE",
        "SYNC",
        "PSYNC",
        "blpop",
        "BRPOP",
        "BLMOVE",
        "BZPOPMIN",
        "BZPOPMAX",
        "BLMPOP",
        "BZMPOP",
        "WAIT",
        "WAITAOF",
        "CLIENT PAUSE",
        "client  pause",
        "DEBUG SLEEP",
    ],
)
def test_blocking_commands_are_rejected(command: str) -> None:
    with pytest.raises(ServiceInputError):
        redis_policy.check_command(command, ["1"], confirm=True)


def test_blocking_subcommands_given_as_args_and_block_option() -> None:
    with pytest.raises(ServiceInputError):
        redis_policy.check_command("CLIENT", ["pause", 100], confirm=True)
    with pytest.raises(ServiceInputError):
        redis_policy.check_command(
            "XREAD", ["count", 1, "block", 0, "streams", "s", "$"], True
        )
    redis_policy.check_command("XREAD", ["count", 1, "streams", "s", "0"], False)
    redis_policy.check_command("CLIENT", ["list"], False)


@pytest.mark.parametrize(
    ("command", "args"),
    [
        ("FLUSHALL", []),
        ("flushdb", []),
        ("SHUTDOWN", []),
        ("CONFIG SET", ["a", "b"]),
        ("config", ["set", "a", "b"]),
        ("CONFIG", ["REWRITE"]),
        ("config", ["resetstat"]),
        ("DEBUG", ["OBJECT", "k"]),
        ("REPLICAOF", ["h", 1]),
        ("SLAVEOF", ["NO", "ONE"]),
        ("CLIENT KILL", ["id", 1]),
        ("SCRIPT", ["FLUSH"]),
        ("FUNCTION", ["flush"]),
        ("FUNCTION", ["DELETE", "lib"]),
        ("MODULE", ["LIST"]),
        ("ACL", ["SETUSER", "u"]),
        ("ACL", ["deluser", "u"]),
    ],
)
def test_destructive_commands_need_confirmation(command: str, args: list[Any]) -> None:
    with pytest.raises(ConfirmationRequiredError) as caught:
        redis_policy.check_command(command, args, confirm=False)
    assert caught.value.code == "confirmation_required"
    redis_policy.check_command(command, args, confirm=True)


def test_harmless_commands_pass() -> None:
    for command, args in [
        ("GET", ["k"]),
        ("CONFIG", ["GET", "maxmemory"]),
        ("INFO", []),
    ]:
        redis_policy.check_command(command, args, confirm=False)


def test_redis_results_convert_recursively_and_binary_safely() -> None:
    result = convert_result(
        [
            b"text",
            b"\xff\xfe",
            3,
            1.5,
            None,
            [b"nested", {b"k": b"v"}],
            {
                b"a",
            },
        ]
    )
    assert result[0] == "text"  # type: ignore[index]
    assert result[1] == {"base64": "//4=", "truncated": False}  # type: ignore[index]
    assert result[2:5] == [3, 1.5, None]  # type: ignore[index]
    assert result[5] == ["nested", {"k": "v"}]  # type: ignore[index]
    assert result[6] == ["a"]  # type: ignore[index]
    assert decode_bytes("héllo".encode()) == "héllo"


@pytest.mark.asyncio
async def test_redis_client_is_binary_pooled_and_reused() -> None:
    service = RedisService()
    first = service._get_client()
    assert service._get_client() is first
    pool = first.connection_pool
    assert pool.connection_kwargs.get("decode_responses") is False
    assert pool.max_connections == 5
    await service.close()
    assert service._client is None


@pytest.mark.asyncio
async def test_redis_response_error_is_422(monkeypatch: pytest.MonkeyPatch) -> None:
    from redis.exceptions import ResponseError

    service = RedisService()
    monkeypatch.setattr(
        service,
        "_raw_command",
        AsyncMock(side_effect=ResponseError("ERR unknown command")),
    )
    with pytest.raises(ServiceInputError, match="Redis error"):
        await service.query("NOPE", [], False)
