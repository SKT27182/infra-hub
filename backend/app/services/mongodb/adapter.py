"""
MongoDB service implementation.
"""

import asyncio
import json
import logging
from typing import Any

from bson import json_util
from pydantic import JsonValue
from pymongo import AsyncMongoClient
from pymongo.errors import ExecutionTimeout, InvalidName, OperationFailure

from app.config import settings
from app.errors import (
    ProtectedResourceError,
    ResourceNotFoundError,
    ServiceInputError,
    UpstreamTimeoutError,
)
from app.serialization import MAX_PAYLOAD_BYTES
from app.services.mongodb.schemas import (
    MongoConnection,
    MongoCountResult,
    MongoDatabaseInfo,
    MongoFindParams,
    MongoFindResult,
    MongoInfo,
    MongoNamesResult,
)

from ..admin_access import admin_access_block
from ..base import BaseService

logger = logging.getLogger(__name__)

PROTECTED_DATABASES = frozenset({"admin", "config", "local"})
FORBIDDEN_OPERATORS = frozenset({"$where", "$function", "$accumulator"})
MAX_DATABASES = 500
STATS_CONCURRENCY = 5


def reject_server_side_javascript(value: Any, depth: int = 0) -> None:
    """Raise 422 if any key anywhere in ``value`` is a JavaScript operator."""
    if depth > 32:
        raise ServiceInputError("Filter is nested too deeply")
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in FORBIDDEN_OPERATORS:
                raise ServiceInputError(f"Operator {key} is not allowed")
            reject_server_side_javascript(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            reject_server_side_javascript(item, depth + 1)


def build_sort(sort: Any) -> list[tuple[str, int]] | None:
    """Normalize ``{field: 1|-1}`` or ``[[field, 1|-1], ...]`` for the driver."""
    if not sort:
        return None
    pairs = list(sort.items()) if isinstance(sort, dict) else list(sort)
    return [(str(field), int(direction)) for field, direction in pairs]


class MongoDBService(BaseService):
    """MongoDB document database service."""

    name = settings.mongodb_service_name
    display_name = settings.mongodb_display_name
    container_name = settings.mongodb_container_name
    admin_url = settings.mongodb_admin_url
    admin_container = settings.mongo_express_container_name

    @property
    def connection_url(self) -> str:
        return f"mongodb://{settings.service_public_host}:{settings.mongo_port}"

    def __init__(self) -> None:
        self._client: AsyncMongoClient[dict[str, Any]] | None = None

    @property
    def timeout_ms(self) -> int:
        return int(settings.service_request_timeout_seconds * 1000)

    def _get_client(self) -> AsyncMongoClient[dict[str, Any]]:
        """One long-lived client (it manages its own connection pool)."""
        if self._client is None:
            self._client = AsyncMongoClient(
                settings.mongo_url,
                serverSelectionTimeoutMS=self.timeout_ms,
                connectTimeoutMS=self.timeout_ms,
                socketTimeoutMS=self.timeout_ms,
                maxPoolSize=10,
            )
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.close()

    async def _database_stats(
        self, name: str, gate: asyncio.Semaphore
    ) -> MongoDatabaseInfo:
        async with gate:
            stats = await self._get_client()[name].command(
                "dbStats", maxTimeMS=self.timeout_ms
            )
        return MongoDatabaseInfo(
            name=name,
            size=int(stats.get("dataSize", 0)),
            collections=int(stats.get("collections", 0)),
            protected=name in PROTECTED_DATABASES,
        )

    async def get_info(self) -> MongoInfo:
        """Databases, collection counts and version."""
        async with self.upstream():
            client = self._get_client()
            names = await client.list_database_names()
            visible = sorted(names)
            gate = asyncio.Semaphore(STATS_CONCURRENCY)
            details = await asyncio.gather(
                *(self._database_stats(n, gate) for n in visible[:MAX_DATABASES])
            )
            server_info = await client.server_info()
        return MongoInfo(
            status=await asyncio.to_thread(self.get_status),
            admin_access=admin_access_block(
                url=settings.mongodb_admin_url,
                instructions=[
                    "Open Mongo Express to browse databases and collections.",
                    "Basic auth is disabled in local compose (ME_CONFIG_BASICAUTH=false).",
                ],
            ),
            connection=MongoConnection(url=self.connection_url),
            databases=list(details),
            databases_truncated=len(visible) > MAX_DATABASES,
            total_collections=sum(d.collections for d in details if not d.protected),
            version=str(server_info.get("version", "unknown")),
        )

    async def overview_metric(self) -> tuple[str, int]:
        async with self.upstream(3.0):
            names = await self._get_client().list_database_names()
        return "databases", len([n for n in names if n not in PROTECTED_DATABASES])

    async def drop_database(self, name: str) -> None:
        """Drop a database (403 for admin/config/local, 404 if absent)."""
        if name in PROTECTED_DATABASES:
            raise ProtectedResourceError(
                "This database is protected and cannot be dropped"
            )
        async with self.upstream():
            client = self._get_client()
            if name not in await client.list_database_names():
                raise ResourceNotFoundError("Database not found")
            await client.drop_database(name)

    async def list_databases(self) -> MongoNamesResult:
        async with self.upstream():
            names = await self._get_client().list_database_names()
        return MongoNamesResult(action="list_databases", result=names, count=len(names))

    async def list_collections(self, database: str) -> MongoNamesResult:
        async with self.upstream():
            names = await self._get_client()[database].list_collection_names()
        return MongoNamesResult(
            action="list_collections", result=names, count=len(names)
        )

    async def find(self, params: MongoFindParams) -> MongoFindResult:
        """Paged ``find`` with server-side time limit and size cap."""
        reject_server_side_javascript(params.filter)
        if params.projection:
            reject_server_side_javascript(params.projection)
        async with self.upstream():
            collection = self._get_client()[params.database][params.collection]
            cursor = collection.find(
                params.filter,
                params.projection,
                max_time_ms=self.timeout_ms,
            )
            sort = build_sort(params.sort)
            if sort:
                cursor = cursor.sort(sort)
            try:
                docs = (
                    await cursor.skip(params.offset).limit(params.limit + 1).to_list()
                )
            except ExecutionTimeout:
                raise UpstreamTimeoutError("MongoDB query timed out") from None
            except (OperationFailure, InvalidName) as exc:
                raise ServiceInputError(
                    f"MongoDB rejected the query: {str(exc)[:200]}"
                ) from None
        page = docs[: params.limit]
        converted: list[dict[str, JsonValue]] = []
        size = 0
        truncated = len(docs) > params.limit
        for doc in page:
            item: dict[str, JsonValue] = json.loads(json_util.dumps(doc))
            item_size = len(json.dumps(item))
            if item_size > MAX_PAYLOAD_BYTES:
                # Never emit an empty page: an oversized document becomes a small
                # placeholder so next_offset always advances.
                item = {
                    "_id": str(doc.get("_id")),
                    "_infra_hub_omitted": "Document larger than 2 MiB",
                }
                item_size = len(json.dumps(item))
            size += item_size
            if size > MAX_PAYLOAD_BYTES:
                truncated = True
                break
            converted.append(item)
        return MongoFindResult(
            result=converted,
            count=len(converted),
            offset=params.offset,
            page_size=params.limit,
            truncated=truncated,
            next_offset=params.offset + len(converted) if truncated else None,
        )

    async def count(
        self, database: str, collection: str, filter_doc: dict[str, JsonValue]
    ) -> MongoCountResult:
        reject_server_side_javascript(filter_doc)
        async with self.upstream():
            try:
                total = await self._get_client()[database][collection].count_documents(
                    filter_doc, maxTimeMS=self.timeout_ms
                )
            except ExecutionTimeout:
                raise UpstreamTimeoutError("MongoDB query timed out") from None
            except OperationFailure as exc:
                raise ServiceInputError(
                    f"MongoDB rejected the query: {str(exc)[:200]}"
                ) from None
        return MongoCountResult(result=total)
