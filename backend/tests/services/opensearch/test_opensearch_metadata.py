"""Opensearch behaviour tests with fake drivers."""

from types import SimpleNamespace

import pytest

from app.services.opensearch import OpenSearchService
from app.services.opensearch.adapter import is_system_index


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
