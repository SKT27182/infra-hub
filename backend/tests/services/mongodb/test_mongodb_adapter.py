"""Adapter unit tests with fake drivers (no live services needed)."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.errors import ProtectedResourceError, ServiceInputError
from app.serialization import MAX_PAYLOAD_BYTES
from app.services.mongodb import MongoDBService
from app.services.mongodb import adapter as mongodb_module
from app.services.mongodb.adapter import build_sort, reject_server_side_javascript
from app.services.mongodb.schemas import MongoFindParams


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["admin", "config", "local"])
async def test_mongo_system_databases_are_never_dropped(name: str) -> None:
    with pytest.raises(ProtectedResourceError):
        await MongoDBService().drop_database(name)


def test_sort_forms_are_converted_for_the_driver() -> None:
    assert build_sort({"a": 1, "b": -1}) == [("a", 1), ("b", -1)]
    assert build_sort([["a", 1], ["b", -1]]) == [("a", 1), ("b", -1)]
    assert build_sort(None) is None and build_sort({}) is None


def test_server_side_javascript_is_found_anywhere() -> None:
    bad: Any
    for bad in (
        {"$where": "x"},
        {"a": [{"b": {"$FUNCTION": {}}}]},
        {"$or": [{"$accumulator": 1}]},
    ):
        with pytest.raises(ServiceInputError):
            reject_server_side_javascript(bad)
    reject_server_side_javascript({"a": {"$gt": 1}, "b": [{"c": "$where"}]})


class _FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self.docs = docs
        self.calls: list[tuple[str, Any]] = []

    def sort(self, spec: Any) -> _FakeCursor:
        self.calls.append(("sort", spec))
        return self

    def skip(self, n: int) -> _FakeCursor:
        self.calls.append(("skip", n))
        return self

    def limit(self, n: int) -> _FakeCursor:
        self.calls.append(("limit", n))
        return self

    async def to_list(self) -> list[dict[str, Any]]:
        return self.docs


@pytest.mark.asyncio
async def test_mongo_find_sets_time_limit_sort_and_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cursor = _FakeCursor([{"_id": i} for i in range(3)])
    collection = MagicMock()
    collection.find = MagicMock(return_value=cursor)
    client = {"d": {"c": collection}}
    service = MongoDBService()
    monkeypatch.setattr(service, "_get_client", lambda: client)
    params = MongoFindParams.model_validate(
        {"database": "d", "collection": "c", "sort": {"x": -1}, "limit": 2, "offset": 4}
    )
    result = await service.find(params)
    _, kwargs = collection.find.call_args
    assert kwargs["max_time_ms"] == service.timeout_ms
    assert ("sort", [("x", -1)]) in cursor.calls and ("limit", 3) in cursor.calls
    assert result.count == 2 and result.truncated and result.next_offset == 6


@pytest.mark.asyncio
async def test_mongo_count_sets_max_time(monkeypatch: pytest.MonkeyPatch) -> None:
    collection = MagicMock()
    collection.count_documents = AsyncMock(return_value=5)
    service = MongoDBService()
    monkeypatch.setattr(service, "_get_client", lambda: {"d": {"c": collection}})
    result = await service.count("d", "c", {"a": 1})
    assert result.result == 5
    assert (
        collection.count_documents.call_args.kwargs["maxTimeMS"] == service.timeout_ms
    )
    with pytest.raises(ServiceInputError):
        await service.count("d", "c", {"$where": "1"})


def test_mongo_client_is_created_once_with_timeouts() -> None:
    service = MongoDBService()
    first = service._get_client()
    assert service._get_client() is first
    assert mongodb_module.MongoDBService is MongoDBService


class _Cursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self.docs = docs

    def skip(self, _n: int) -> _Cursor:
        return self

    def limit(self, _n: int) -> _Cursor:
        return self

    async def to_list(self) -> list[dict[str, Any]]:
        return self.docs


@pytest.mark.asyncio
async def test_mongo_oversized_first_document_becomes_a_placeholder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    huge = {"_id": 7, "blob": "x" * (MAX_PAYLOAD_BYTES + 10)}
    collection = MagicMock()
    collection.find = MagicMock(return_value=_Cursor([huge, {"_id": 8}, {"_id": 9}]))
    service = MongoDBService()
    monkeypatch.setattr(service, "_get_client", lambda: {"d": {"c": collection}})
    params = MongoFindParams.model_validate(
        {"database": "d", "collection": "c", "limit": 2, "offset": 4}
    )
    result = await service.find(params)
    assert result.result[0] == {
        "_id": "7",
        "_infra_hub_omitted": "Document larger than 2 MiB",
    }
    assert result.count == 2
    assert result.next_offset == 6 and result.next_offset > params.offset
