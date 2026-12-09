"""Version, connection URL, published ports and protected-resource flags."""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.config import settings
from app.routers.health import published_ports
from app.schemas import ServiceStatus
from app.services import overview
from app.services.base import version_from_image
from app.services.mongodb import MongoDBService
from app.services.opensearch import OpenSearchService, is_system_index
from app.services.postgres import PostgresService
from app.services.registry import SERVICES
from tests.test_containers_api import FakeContainer, install, make_client


@pytest.mark.parametrize(
    ("image", "expected"),
    [
        ("postgres:18.7@sha256:abc", "18.7"),
        ("postgres:18.7", "18.7"),
        ("qdrant/qdrant:v1.20.3", "1.20.3"),
        ("neo4j:2026.10.2-community", "2026.10.2-community"),
        ("registry.local:5000/team/redis:8.8.6", "8.8.6"),
        ("redis", None),
        ("registry.local:5000/redis", None),
        ("", None),
    ],
)
def test_version_comes_from_the_image_tag(image: str, expected: str | None) -> None:
    assert version_from_image(image) == expected


def test_connection_urls_are_public_and_secret_free() -> None:
    urls = {name: service.connection_url for name, service in SERVICES.items()}
    assert urls["postgres"].startswith("postgresql://")
    assert urls["redis"].startswith("redis://")
    assert urls["mongodb"].startswith("mongodb://")
    assert urls["neo4j"].startswith("bolt://")
    assert urls["rustfs"].startswith("http://")
    secrets = [
        settings.postgres_password.get_secret_value(),
        settings.redis_password.get_secret_value(),
        settings.rustfs_secret_key.get_secret_value(),
    ]
    for url in urls.values():
        assert "@" not in url
        assert not any(secret and secret in url for secret in secrets)


@pytest.mark.asyncio
async def test_overview_items_carry_version_and_connection_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = SERVICES["redis"]
    status = ServiceStatus(
        name="redis", display_name="Redis", running=True, healthy=True
    )
    monkeypatch.setattr(service, "get_status", lambda: status)
    monkeypatch.setattr(service, "image_version", lambda: "8.8.6")
    monkeypatch.setattr(service, "overview_metric", AsyncMock(return_value=("keys", 3)))
    item = await overview._one("redis")
    assert item.version == "8.8.6"
    assert item.connection_url == service.connection_url

    monkeypatch.setattr(service, "image_version", lambda: None)
    assert (await overview._one("redis")).version is None


def test_published_ports_only_include_host_bindings() -> None:
    bindings: dict[str, Any] = {
        "9200/tcp": [
            {"HostIp": "127.0.0.1", "HostPort": "9200"},
            {"HostIp": "::", "HostPort": "9200"},
        ],
        "9300/tcp": None,
        "9600/udp": [{"HostIp": "0.0.0.0", "HostPort": "9601"}],
        "bad/tcp": [{"HostIp": "127.0.0.1", "HostPort": "x"}],
    }
    result = published_ports(bindings)
    assert [(p.host_ip, p.host_port, p.container_port, p.protocol) for p in result] == [
        ("127.0.0.1", 9200, 9200, "tcp"),
        ("0.0.0.0", 9601, 9600, "udp"),
    ]
    assert published_ports(None) == []


def test_container_list_exposes_published_ports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    published = FakeContainer("infra-redis", "running", "healthy")
    published.attrs["NetworkSettings"] = {
        "Ports": {
            "6379/tcp": [{"HostIp": "127.0.0.1", "HostPort": "63791"}],
            "6380/tcp": None,
        }
    }
    install(monkeypatch, [published, FakeContainer("infra-qdrant", "exited")])
    body = make_client().get("/api/v2/containers").json()
    assert body[0]["published"] == [
        {
            "host_ip": "127.0.0.1",
            "host_port": 63791,
            "container_port": 6379,
            "protocol": "tcp",
        }
    ]
    assert body[0]["ports"] == ["6379/tcp", "6380/tcp"]
    assert body[1]["published"] == []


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
        "app.services.postgres.PostgresInfo", lambda **kw: SimpleNamespace(**kw)
    )
    info = await service._fetch_info()
    flags = {db.name: db.protected for db in info.databases}
    assert flags == {
        settings.postgres_db: True,
        settings.infra_hub_db_name: True,
        "postgres": True,
        "ih_scratch": False,
    }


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


@pytest.mark.asyncio
async def test_opensearch_flags_system_indices_and_overview_excludes_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = OpenSearchService()
    rows = [
        {
            "index": "docs",
            "docs.count": "4",
            "store.size": "1kb",
            "health": "green",
            "status": "open",
        },
        {
            "index": ".kibana_1",
            "docs.count": "1",
            "store.size": "1kb",
            "health": "green",
            "status": "open",
        },
    ]
    fake = SimpleNamespace(cat=SimpleNamespace(indices=lambda **_: rows))
    monkeypatch.setattr(service, "_get_client", lambda: fake)
    everything = await service._indices()
    assert [(i.name, i.protected) for i in everything] == [
        (".kibana_1", True),
        ("docs", False),
    ]
    assert [i.name for i in await service._indices(include_system=False)] == ["docs"]
    assert is_system_index("_all") and not is_system_index("docs")
