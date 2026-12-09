"""
Qdrant vector database service implementation.
"""

import asyncio
import logging
import math
from typing import Any

from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import UnexpectedResponse

from app.config import settings
from app.errors import ResourceNotFoundError, ServiceInputError
from app.serialization import to_json_safe
from app.services.qdrant.schemas import (
    QdrantCollectionDetail,
    QdrantCollectionInfo,
    QdrantCollectionResult,
    QdrantCollectionsResult,
    QdrantConnection,
    QdrantInfo,
    QdrantPoint,
    QdrantScoredPoint,
    QdrantScrollParams,
    QdrantScrollResult,
    QdrantSearchParams,
    QdrantSearchResult,
)

from ..admin_access import admin_access_block
from ..base import BaseService

logger = logging.getLogger(__name__)

MAX_COLLECTIONS = 500
DETAIL_CONCURRENCY = 5


def _point_id(value: str | int) -> str | int:
    """Point ids are unsigned integers or UUID strings; digits-only text is an int."""
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return value


class QdrantService(BaseService):
    """Qdrant vector database service."""

    name = settings.qdrant_service_name
    display_name = settings.qdrant_display_name
    container_name = settings.qdrant_container_name
    admin_url = settings.qdrant_admin_url

    @property
    def connection_url(self) -> str:
        return f"http://{settings.service_public_host}:{settings.qdrant_http_port}"

    def __init__(self) -> None:
        self._client: AsyncQdrantClient | None = None

    def _get_client(self) -> AsyncQdrantClient:
        """One long-lived async client."""
        if self._client is None:
            self._client = AsyncQdrantClient(
                host=settings.qdrant_endpoint.host,
                port=settings.qdrant_endpoint.port,
                api_key=settings.qdrant_api_key.get_secret_value(),
                https=False,
                check_compatibility=False,
                timeout=max(1, math.ceil(settings.service_request_timeout_seconds)),
            )
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.close()

    async def _detail(self, name: str, gate: asyncio.Semaphore) -> QdrantCollectionInfo:
        try:
            async with gate, asyncio.timeout(settings.service_request_timeout_seconds):
                info = await self._get_client().get_collection(name)
        except (TimeoutError, UnexpectedResponse, ValueError):
            return QdrantCollectionInfo(name=name, error="Could not get details")
        return QdrantCollectionInfo(
            name=name,
            indexed_vectors=info.indexed_vectors_count,
            points=info.points_count,
        )

    async def get_info(self) -> QdrantInfo:
        """Collections with point counts (bounded concurrency)."""
        async with self.upstream(settings.service_request_timeout_seconds * 3):
            response = await self._get_client().get_collections()
            gate = asyncio.Semaphore(DETAIL_CONCURRENCY)
            details = await asyncio.gather(
                *(
                    self._detail(c.name, gate)
                    for c in response.collections[:MAX_COLLECTIONS]
                )
            )
        api_key_set = bool(settings.qdrant_api_key.get_secret_value())
        return QdrantInfo(
            status=await asyncio.to_thread(self.get_status),
            admin_access=admin_access_block(
                url=settings.qdrant_admin_url,
                instructions=[
                    "Open the Qdrant dashboard.",
                    "When prompted for an API key, use the value of QDRANT_API_KEY in the root .env.",
                    "Apps must pass the same key in the api-key header or QdrantClient api_key.",
                ],
                api_key_required=api_key_set,
                login={"api_key_env": "QDRANT_API_KEY"} if api_key_set else None,
            ),
            connection=QdrantConnection(
                url=self.connection_url,
                host=settings.service_public_host,
                port=settings.qdrant_http_port,
            ),
            collections=list(details),
            total_collections=len(response.collections),
            collections_truncated=len(response.collections) > MAX_COLLECTIONS,
        )

    async def overview_metric(self) -> tuple[str, int]:
        async with self.upstream(3.0):
            response = await self._get_client().get_collections()
        return "collections", len(response.collections)

    async def delete_collection(self, name: str) -> None:
        """Delete a collection; 404 if absent."""
        async with self.upstream():
            client = self._get_client()
            if not await client.collection_exists(name):
                raise ResourceNotFoundError("Collection not found")
            await client.delete_collection(name)

    async def list_collections(self) -> QdrantCollectionsResult:
        async with self.upstream():
            response = await self._get_client().get_collections()
        return QdrantCollectionsResult(
            result=[c.name for c in response.collections[:MAX_COLLECTIONS]],
            truncated=len(response.collections) > MAX_COLLECTIONS,
        )

    async def collection_info(self, collection: str) -> QdrantCollectionResult:
        async with self.upstream():
            try:
                info = await self._get_client().get_collection(collection)
            except UnexpectedResponse as exc:
                raise self._map_response_error(exc) from None
        return QdrantCollectionResult(
            result=QdrantCollectionDetail(
                name=collection,
                status=info.status.value if info.status else None,
                points_count=info.points_count,
                indexed_vectors_count=info.indexed_vectors_count,
            )
        )

    async def scroll(self, params: QdrantScrollParams) -> QdrantScrollResult:
        """One page of points; pass the previous ``next_page_offset`` as ``offset``."""
        offset = _point_id(params.offset) if params.offset is not None else None
        async with self.upstream():
            try:
                points, next_offset = await self._get_client().scroll(
                    collection_name=params.collection,
                    limit=params.limit,
                    offset=offset,
                    with_payload=params.with_payload,
                    with_vectors=params.with_vectors,
                )
            except UnexpectedResponse as exc:
                raise self._map_response_error(exc) from None
        return QdrantScrollResult(
            result=[
                QdrantPoint(
                    id=str(point.id),
                    payload=to_json_safe(point.payload) if params.with_payload else None,  # type: ignore[arg-type]
                    vector=to_json_safe(point.vector) if params.with_vectors else None,
                )
                for point in points
            ],
            count=len(points),
            next_page_offset=str(next_offset) if next_offset is not None else None,
        )

    async def search(self, params: QdrantSearchParams) -> QdrantSearchResult:
        async with self.upstream():
            try:
                response: Any = await self._get_client().query_points(
                    collection_name=params.collection,
                    query=params.vector,
                    limit=params.limit,
                    with_payload=params.with_payload,
                )
            except UnexpectedResponse as exc:
                raise self._map_response_error(exc) from None
        points = response.points
        return QdrantSearchResult(
            result=[
                QdrantScoredPoint(
                    id=str(p.id),
                    score=float(p.score),
                    payload=to_json_safe(p.payload) if params.with_payload else None,  # type: ignore[arg-type]
                )
                for p in points
            ],
            count=len(points),
        )

    @staticmethod
    def _map_response_error(exc: UnexpectedResponse) -> Exception:
        if exc.status_code == 404:
            return ResourceNotFoundError("Collection not found")
        if exc.status_code in {400, 422}:
            return ServiceInputError("Qdrant rejected the request (check vector size)")
        return exc
