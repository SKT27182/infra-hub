"""Adapter unit tests with fake drivers (no live services needed)."""

import asyncio
import math
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config import settings
from app.errors import ResourceNotFoundError
from app.services.qdrant import QdrantService
from app.services.qdrant.schemas import QdrantScrollParams


@pytest.mark.asyncio
async def test_qdrant_scroll_forwards_offset_and_returns_next(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scroll = AsyncMock(
        return_value=([SimpleNamespace(id=5, payload={"a": 1}, vector=None)], 6)
    )
    service = QdrantService()
    monkeypatch.setattr(service, "_get_client", lambda: SimpleNamespace(scroll=scroll))
    params = QdrantScrollParams(collection="c", limit=1, offset="5")
    result = await service.scroll(params)
    assert scroll.call_args.kwargs["offset"] == 5  # digits become an int point id
    assert result.next_page_offset == "6" and result.result[0].id == "5"
    uuid_offset = "6f9619ff-8b86-d011-b42d-00c04fc964ff"
    await service.scroll(QdrantScrollParams(collection="c", offset=uuid_offset))
    assert scroll.call_args.kwargs["offset"] == uuid_offset
    await service.scroll(QdrantScrollParams(collection="c"))
    assert scroll.call_args.kwargs["offset"] is None


@pytest.mark.asyncio
async def test_qdrant_404_is_not_found_and_info_isolated_per_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = QdrantService()
    missing = UnexpectedResponse(404, "Not found", b"", {})  # type: ignore[arg-type]
    fake = SimpleNamespace(
        get_collection=AsyncMock(side_effect=missing),
        collection_exists=AsyncMock(return_value=False),
    )
    monkeypatch.setattr(service, "_get_client", lambda: fake)
    with pytest.raises(ResourceNotFoundError):
        await service.collection_info("nope")
    with pytest.raises(ResourceNotFoundError):
        await service.delete_collection("nope")
    gate = asyncio.Semaphore(1)
    detail = await service._detail("nope", gate)
    assert detail.error == "Could not get details"


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [0.2, 0.5, 1.0, 2.5])
async def test_qdrant_client_timeout_is_at_least_one_second(
    monkeypatch: pytest.MonkeyPatch, seconds: float
) -> None:
    monkeypatch.setattr(settings, "service_request_timeout_seconds", seconds)
    captured: dict[str, Any] = {}

    def fake_client(**kwargs: Any) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("app.services.qdrant.adapter.AsyncQdrantClient", fake_client)
    QdrantService()._get_client()
    assert captured["timeout"] == max(1, math.ceil(seconds))
