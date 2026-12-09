"""Mongodb behaviour tests with fake drivers."""

import asyncio
from typing import Any

import pytest

from app.services.mongodb import MongoDBService


@pytest.mark.asyncio
async def test_mongo_info_flags_system_databases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = MongoDBService()

    class _Db:
        async def command(self, *_: Any, **__: Any) -> dict[str, int]:
            return {"dataSize": 5, "collections": 2}

    client = {"admin": _Db(), "shop": _Db()}
    monkeypatch.setattr(service, "_get_client", lambda: client)
    gate = asyncio.Semaphore(1)
    assert (await service._database_stats("admin", gate)).protected is True
    assert (await service._database_stats("shop", gate)).protected is False
