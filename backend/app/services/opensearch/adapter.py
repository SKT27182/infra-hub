"""
OpenSearch service implementation (full-text, autocomplete, k-NN).
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from opensearchpy import OpenSearch, RequestsHttpConnection
from opensearchpy.exceptions import NotFoundError, RequestError
from pydantic import JsonValue

from app.config import settings
from app.errors import ProtectedResourceError, ResourceNotFoundError, ServiceInputError
from app.serialization import to_json_safe
from app.services.opensearch.schemas import (
    OpenSearchCluster,
    OpenSearchConnection,
    OpenSearchHealthResult,
    OpenSearchHitsResult,
    OpenSearchIndexDetail,
    OpenSearchIndexInfoResult,
    OpenSearchIndexSummary,
    OpenSearchIndicesResult,
    OpenSearchInfo,
    OpenSearchKnnParams,
    OpenSearchSearchParams,
    OpenSearchSuggestParams,
    OpenSearchSuggestResult,
)
from app.validators import opensearch_index_name

from ..admin_access import admin_access_block
from ..base import BaseService

logger = logging.getLogger(__name__)

MAX_SIZE = 100
MAX_INDICES = 500
WILDCARD_CHARS = frozenset("*?,")


def clamp_size(value: Any, default: int) -> int:
    """Clamp a requested ``size`` to 1..MAX_SIZE."""
    try:
        size = int(value) if value is not None else default
    except (TypeError, ValueError):
        size = default
    return max(1, min(size, MAX_SIZE))


def is_system_index(name: str) -> bool:
    """System indices (dot- or underscore-prefixed) are never deletable."""
    return name.startswith((".", "_"))


def check_deletable(name: str) -> str:
    """Validate an index name for deletion: 403 for protected targets, 422 if invalid."""
    if (
        name in {"_all", "*"}
        or any(ch in WILDCARD_CHARS for ch in name)
        or is_system_index(name)
    ):
        raise ProtectedResourceError(
            "System indices, wildcards and _all cannot be deleted"
        )
    try:
        return opensearch_index_name(name)
    except ValueError:
        raise ServiceInputError("Invalid index name") from None


def _summary(row: dict[str, Any]) -> OpenSearchIndexSummary:
    return OpenSearchIndexSummary(
        name=str(row.get("index", "")),
        docs_count=int(row.get("docs.count") or 0),
        store_size=row.get("store.size"),
        health=row.get("health"),
        status=row.get("status"),
        protected=is_system_index(str(row.get("index", ""))),
    )


class OpenSearchService(BaseService):
    """OpenSearch full-text / vector retrieval service."""

    name = settings.opensearch_service_name
    display_name = settings.opensearch_display_name
    container_name = settings.opensearch_container_name
    admin_url = settings.opensearch_admin_url
    admin_container = settings.opensearch_dashboards_container_name

    def __init__(self) -> None:
        self._client: OpenSearch | None = None

    @property
    def connection_url(self) -> str:
        return settings.opensearch_url

    def _get_client(self) -> OpenSearch:
        """One long-lived client (urllib3 pool underneath)."""
        if self._client is None:
            self._client = OpenSearch(
                hosts=[
                    {
                        "host": settings.opensearch_endpoint.host,
                        "port": settings.opensearch_endpoint.port,
                    }
                ],
                use_ssl=False,
                verify_certs=False,
                ssl_show_warn=False,
                connection_class=RequestsHttpConnection,
                timeout=settings.service_request_timeout_seconds,
                max_retries=0,
            )
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await asyncio.to_thread(client.close)

    async def _call[T](self, func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        return await asyncio.to_thread(func, *args, **kwargs)

    async def _indices(
        self, include_system: bool = True
    ) -> list[OpenSearchIndexSummary]:
        """Indices sorted by name; system indices are flagged ``protected``."""
        rows = await self._call(
            self._get_client().cat.indices,
            format="json",
            h="index,docs.count,store.size,health,status",
        )
        summaries = [_summary(row) for row in (rows or [])]
        if not include_system:
            summaries = [s for s in summaries if not s.protected]
        return sorted(summaries, key=lambda s: s.name)

    async def get_info(self) -> OpenSearchInfo:
        """Cluster health and visible indices."""
        async with self.upstream():
            health = await self._call(self._get_client().cluster.health)
            visible = await self._indices()
        return OpenSearchInfo(
            status=await asyncio.to_thread(self.get_status),
            admin_access=admin_access_block(
                url=settings.opensearch_admin_url,
                instructions=[
                    "Open OpenSearch Dashboards to explore indices and run Dev Tools queries.",
                    "Local stack runs with the security plugin disabled (no login).",
                    "Apps connect to the HTTP endpoint for BM25, autocomplete, and k-NN search.",
                ],
            ),
            connection=OpenSearchConnection(
                url=self.connection_url,
                host=settings.service_public_host,
                port=settings.opensearch_port,
                dashboards_url=settings.opensearch_admin_url,
            ),
            cluster=OpenSearchCluster(
                name=health.get("cluster_name"),
                status=health.get("status"),
                number_of_nodes=health.get("number_of_nodes"),
                active_shards=health.get("active_shards"),
            ),
            indices=visible[:MAX_INDICES],
            total_indices=len(visible),
            indices_truncated=len(visible) > MAX_INDICES,
        )

    async def overview_metric(self) -> tuple[str, int]:
        async with self.upstream(3.0):
            return "indices", len(await self._indices(include_system=False))

    async def delete_index(self, name: str) -> None:
        """Delete one concrete index (403 protected, 404 absent)."""
        concrete = check_deletable(name)
        async with self.upstream():
            client = self._get_client()
            try:
                await self._call(client.indices.delete, index=concrete)
            except NotFoundError:
                raise ResourceNotFoundError("Index not found") from None

    async def cluster_health(self) -> OpenSearchHealthResult:
        async with self.upstream():
            health = await self._call(self._get_client().cluster.health)
        return OpenSearchHealthResult(result=to_json_safe(health))  # type: ignore[arg-type]

    async def list_indices(self) -> OpenSearchIndicesResult:
        async with self.upstream():
            visible = await self._indices()
        return OpenSearchIndicesResult(
            result=visible[:MAX_INDICES],
            count=len(visible),
            truncated=len(visible) > MAX_INDICES,
        )

    async def index_info(self, index: str) -> OpenSearchIndexInfoResult:
        async with self.upstream():
            client = self._get_client()
            try:
                stats = await self._call(client.indices.stats, index=index)
                mapping = await self._call(client.indices.get_mapping, index=index)
            except NotFoundError:
                raise ResourceNotFoundError("Index not found") from None
        return OpenSearchIndexInfoResult(
            result=OpenSearchIndexDetail(
                name=index,
                stats=to_json_safe(stats.get("indices", {}).get(index, {})),  # type: ignore[arg-type]
                mappings=to_json_safe(mapping.get(index, {}).get("mappings", {})),  # type: ignore[arg-type]
            )
        )

    async def _search(self, index: str, body: dict[str, Any]) -> dict[str, Any]:
        async with self.upstream():
            try:
                response: dict[str, Any] = await self._call(
                    self._get_client().search, index=index, body=body
                )
            except NotFoundError:
                raise ResourceNotFoundError("Index not found") from None
            except RequestError as exc:
                raise ServiceInputError(
                    f"OpenSearch rejected the query ({exc.error})"
                ) from None
        return response

    @staticmethod
    def _hits(action: str, response: dict[str, Any]) -> OpenSearchHitsResult:
        hits = response.get("hits", {})
        return OpenSearchHitsResult(
            action="knn_search" if action == "knn_search" else "search",
            total=to_json_safe(hits.get("total")),
            count=len(hits.get("hits", [])),
            result=[to_json_safe(h) for h in hits.get("hits", [])],  # type: ignore[misc]
            suggest=to_json_safe(response.get("suggest")) if response.get("suggest") else None,  # type: ignore[arg-type]
        )

    async def search(self, params: OpenSearchSearchParams) -> OpenSearchHitsResult:
        if params.body is not None:
            body: dict[str, Any] = {
                **params.body,
                "size": clamp_size(params.body.get("size"), params.size),
            }
        else:
            body = {
                "size": params.size,
                "query": {"match": {params.field: params.query}},
            }
        return self._hits("search", await self._search(params.index, body))

    async def knn_search(self, params: OpenSearchKnnParams) -> OpenSearchHitsResult:
        body = {
            "size": params.k,
            "query": {"knn": {params.field: {"vector": params.vector, "k": params.k}}},
        }
        return self._hits("knn_search", await self._search(params.index, body))

    async def suggest(self, params: OpenSearchSuggestParams) -> OpenSearchSuggestResult:
        body = {
            "suggest": {
                "completion_suggest": {
                    "prefix": params.text,
                    "completion": {
                        "field": params.field,
                        "size": params.size,
                        "skip_duplicates": True,
                    },
                }
            }
        }
        response = await self._search(params.index, body)
        suggest: dict[str, JsonValue] = to_json_safe(response.get("suggest", {}))  # type: ignore[assignment]
        return OpenSearchSuggestResult(result=suggest)
