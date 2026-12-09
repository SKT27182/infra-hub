"""Postgres behaviour tests with fake drivers."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from app.config import settings
from app.services.postgres import PostgresService


class _Conn:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    async def fetch(self, *_: Any) -> list[dict[str, Any]]:
        return self._rows

    async def fetchval(self, query: str) -> Any:
        return "100" if "max_connections" in query else 1


class _Pool:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def acquire(self) -> Any:
        conn = _Conn(self._rows)

        class _Ctx:
            async def __aenter__(self_inner) -> _Conn:
                return conn

            async def __aexit__(self_inner, *_: Any) -> None:
                return None

        return _Ctx()


@pytest.mark.asyncio
async def test_postgres_info_flags_protected_databases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = PostgresService()
    rows = [
        {"name": settings.postgres_db, "size": 1},
        {"name": settings.infra_hub_db_name, "size": 2},
        {"name": "postgres", "size": 3},
        {"name": "ih_scratch", "size": 4},
    ]

    async def get_pool() -> _Pool:
        return _Pool(rows)

    monkeypatch.setattr(service, "_get_pool", get_pool)
    monkeypatch.setattr(service, "get_status", lambda: MagicMock())
    monkeypatch.setattr(
        "app.services.postgres.adapter.PostgresInfo", lambda **kw: SimpleNamespace(**kw)
    )
    info = await service._fetch_info()
    flags = {db.name: db.protected for db in info.databases}
    assert flags == {
        settings.postgres_db: True,
        settings.infra_hub_db_name: True,
        "postgres": True,
        "ih_scratch": False,
    }
