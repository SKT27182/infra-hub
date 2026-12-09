"""Adapter unit tests with fake drivers (no live services needed)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from opensearchpy.exceptions import NotFoundError

from app.errors import ProtectedResourceError, ResourceNotFoundError, ServiceInputError
from app.schemas import ServiceStatus
from app.services.opensearch import OpenSearchService
from app.services.opensearch import adapter as opensearch_module
from app.services.opensearch.adapter import _summary, check_deletable, clamp_size


@pytest.mark.parametrize(
    "name", [".kibana", "_all", "*", "logs-*", "a,b", "_x", ".opendistro"]
)
def test_opensearch_protected_targets_are_403(name: str) -> None:
    with pytest.raises(ProtectedResourceError):
        check_deletable(name)


@pytest.mark.parametrize("name", ["UPPER", "has space", "a#b", "a/b"])
def test_opensearch_invalid_names_are_422(name: str) -> None:
    with pytest.raises(ServiceInputError):
        check_deletable(name)


def test_opensearch_clamps_size() -> None:
    assert clamp_size(10_000, 10) == 100
    assert clamp_size(0, 10) == 1
    assert clamp_size("x", 7) == 7
    assert clamp_size(None, 10) == 10


@pytest.mark.asyncio
async def test_opensearch_delete_404_and_no_call_for_protected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = OpenSearchService()
    indices = SimpleNamespace(delete=MagicMock(side_effect=NotFoundError(404, "x", {})))
    monkeypatch.setattr(
        service, "_get_client", lambda: SimpleNamespace(indices=indices)
    )
    with pytest.raises(ResourceNotFoundError):
        await service.delete_index("ih_test_missing")
    indices.delete.reset_mock()
    with pytest.raises(ProtectedResourceError):
        await service.delete_index(".kibana")
    indices.delete.assert_not_called()
    assert opensearch_module.OpenSearchService is OpenSearchService


@pytest.mark.asyncio
async def test_opensearch_reports_true_totals_when_truncated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    total = opensearch_module.MAX_INDICES + 25
    rows = [_summary({"index": f"idx{i:04d}", "docs.count": "1"}) for i in range(total)]
    service = OpenSearchService()
    monkeypatch.setattr(service, "_indices", AsyncMock(return_value=rows))
    monkeypatch.setattr(service, "_call", AsyncMock(return_value={}))
    monkeypatch.setattr(
        service,
        "get_status",
        lambda: ServiceStatus(
            name="opensearch", display_name="OpenSearch", running=True, healthy=True
        ),
    )
    listed = await service.list_indices()
    assert listed.count == total and listed.truncated
    assert len(listed.result) == opensearch_module.MAX_INDICES
    info = await service.get_info()
    assert info.total_indices == total and info.indices_truncated
    assert isinstance(SimpleNamespace, type)
