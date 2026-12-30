"""Managed-service endpoints: status, info, actions, resources and queries."""

import asyncio
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.auth.security import get_current_user
from app.config import settings
from app.errors import ResourceNotFoundError, UpstreamTimeoutError
from app.schemas import (
    ResourceCreated,
    ServiceActionResponse,
    ServiceHealthDetails,
    ServiceHealthResponse,
    ServiceListResponse,
    ServiceLogsResponse,
    ServicesOverviewResponse,
    ServiceStatus,
)
from app.services.base import BaseService
from app.services.mongodb.schemas import (
    MongoCountResult,
    MongoFindResult,
    MongoNamesResult,
    MongoQueryRequest,
    MongoQueryResponse,
)
from app.services.neo4j.schemas import (
    Neo4jCypherResult,
    Neo4jNamesResult,
    Neo4jNodeCountsResult,
    Neo4jQueryRequest,
    Neo4jQueryResponse,
)
from app.services.opensearch.schemas import (
    OpenSearchHealthResult,
    OpenSearchHitsResult,
    OpenSearchIndexInfoResult,
    OpenSearchIndicesResult,
    OpenSearchQueryRequest,
    OpenSearchQueryResponse,
    OpenSearchSuggestResult,
)
from app.services.overview import overview_cache
from app.services.postgres.schemas import PostgresQueryRequest, PostgresQueryResponse
from app.services.qdrant.schemas import (
    QdrantCollectionResult,
    QdrantCollectionsResult,
    QdrantQueryRequest,
    QdrantQueryResponse,
    QdrantScrollResult,
    QdrantSearchResult,
)
from app.services.redis.schemas import RedisQueryRequest, RedisQueryResponse
from app.services.registry import (
    SERVICES,
    mongodb,
    neo4j,
    opensearch,
    postgres,
    qdrant,
    redis,
    rustfs,
)
from app.services.responses import ServiceInfoResponse
from app.services.rustfs.schemas import (
    RustFSBucketsResult,
    RustFSObjectsResult,
    RustFSQueryRequest,
    RustFSQueryResponse,
    RustFSStatResult,
)
from app.validators import (
    BucketName,
    MongoDatabaseName,
    PostgresDatabaseName,
    QdrantCollectionName,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/services",
    tags=["Services"],
    dependencies=[Depends(get_current_user)],
)

ServiceNameParam = Annotated[str, Path(min_length=1, max_length=32)]
INFO_TIMEOUT_MULTIPLIER = 3


def _service(name: str) -> BaseService:
    service = SERVICES.get(name)
    if service is None:
        raise ResourceNotFoundError("Service not found")
    return service


# --- status -----------------------------------------------------------------


@router.get("", response_model=ServiceListResponse)
async def list_services() -> ServiceListResponse:
    """All services with their Docker status."""
    statuses = await asyncio.gather(
        *(asyncio.to_thread(service.get_status) for service in SERVICES.values())
    )
    healthy = len([s for s in statuses if s.healthy])
    return ServiceListResponse(
        services=list(statuses),
        total=len(statuses),
        healthy=healthy,
        unhealthy=len(statuses) - healthy,
    )


@router.get("/overview", response_model=ServicesOverviewResponse)
async def services_overview() -> ServicesOverviewResponse:
    """Status plus one cheap metric per service (cached for a few seconds)."""
    return await overview_cache.get()


@router.get("/{name}", response_model=ServiceStatus)
async def get_service(name: ServiceNameParam) -> ServiceStatus:
    return await asyncio.to_thread(_service(name).get_status)


@router.get("/{name}/info", response_model=ServiceInfoResponse)
async def get_service_info(name: ServiceNameParam) -> dict[str, object]:
    """Detailed, service-specific information (bounded by a timeout)."""
    service = _service(name)
    try:
        async with asyncio.timeout(
            settings.service_request_timeout_seconds * INFO_TIMEOUT_MULTIPLIER
        ):
            info = await service.get_info()
    except TimeoutError:
        raise UpstreamTimeoutError(
            f"{service.display_name} request timed out"
        ) from None
    return {"name": name, "info": info}


@router.get("/{name}/health", response_model=ServiceHealthResponse)
async def get_service_health(name: ServiceNameParam) -> ServiceHealthResponse:
    current = await asyncio.to_thread(_service(name).get_status)
    return ServiceHealthResponse(
        healthy=current.healthy,
        message="Healthy" if current.healthy else "Unhealthy",
        details=ServiceHealthDetails(status=current.status, running=current.running),
    )


@router.get("/{name}/logs", response_model=ServiceLogsResponse)
async def get_service_logs(
    name: ServiceNameParam, tail: Annotated[int, Query(ge=1, le=1000)] = 100
) -> ServiceLogsResponse:
    logs = await asyncio.to_thread(_service(name).get_logs, tail=tail)
    return ServiceLogsResponse(service=name, logs=logs, lines=len(logs.splitlines()))


# --- container actions --------------------------------------------------------


async def _service_action(
    name: str, action: Literal["start", "stop", "restart"]
) -> ServiceActionResponse:
    containers = await _service(name).action(action)
    logger.info("Service %s completed for %s", action, name)
    return ServiceActionResponse.model_validate(
        {
            "success": True,
            "action": action,
            "service": name,
            "containers": containers,
            "message": f"Service {action} completed",
        }
    )


@router.post("/{name}/start", response_model=ServiceActionResponse)
async def start_service(name: ServiceNameParam) -> ServiceActionResponse:
    return await _service_action(name, "start")


@router.post("/{name}/stop", response_model=ServiceActionResponse)
async def stop_service(name: ServiceNameParam) -> ServiceActionResponse:
    return await _service_action(name, "stop")


@router.post("/{name}/restart", response_model=ServiceActionResponse)
async def restart_service(name: ServiceNameParam) -> ServiceActionResponse:
    return await _service_action(name, "restart")


async def _admin_action(
    name: str, action: Literal["start", "stop"]
) -> ServiceActionResponse:
    container = await _service(name).admin_action(action)
    logger.info("Admin UI %s completed for %s", action, name)
    return ServiceActionResponse.model_validate(
        {
            "success": True,
            "action": action,
            "service": name,
            "containers": [container],
            "message": f"Admin UI {action} completed",
        }
    )


@router.post("/{name}/admin/start", response_model=ServiceActionResponse)
async def start_service_admin(name: ServiceNameParam) -> ServiceActionResponse:
    """Start only a service's detachable admin UI."""
    return await _admin_action(name, "start")


@router.post("/{name}/admin/stop", response_model=ServiceActionResponse)
async def stop_service_admin(name: ServiceNameParam) -> ServiceActionResponse:
    """Stop only a service's detachable admin UI."""
    return await _admin_action(name, "stop")


# --- resources: create (201) / delete (204) ---------------------------------


@router.post(
    "/postgres/databases/{db_name}",
    status_code=status.HTTP_201_CREATED,
    response_model=ResourceCreated,
)
async def create_pg_db(db_name: PostgresDatabaseName) -> ResourceCreated:
    await postgres.create_database(db_name)
    return ResourceCreated(name=db_name)


@router.delete("/postgres/databases/{db_name}", status_code=status.HTTP_204_NO_CONTENT)
async def drop_pg_db(db_name: PostgresDatabaseName) -> Response:
    await postgres.drop_database(db_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/rustfs/buckets/{bucket_name}",
    status_code=status.HTTP_201_CREATED,
    response_model=ResourceCreated,
)
async def create_rustfs_bucket(bucket_name: BucketName) -> ResourceCreated:
    await rustfs.create_bucket(bucket_name)
    return ResourceCreated(name=bucket_name)


@router.delete("/rustfs/buckets/{bucket_name}", status_code=status.HTTP_204_NO_CONTENT)
async def drop_rustfs_bucket(bucket_name: BucketName) -> Response:
    await rustfs.drop_bucket(bucket_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/mongodb/databases/{db_name}", status_code=status.HTTP_204_NO_CONTENT)
async def drop_mongodb_db(db_name: MongoDatabaseName) -> Response:
    await mongodb.drop_database(db_name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/qdrant/collections/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_qdrant_coll(name: QdrantCollectionName) -> Response:
    await qdrant.delete_collection(name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/opensearch/indices/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_opensearch_index(
    name: Annotated[str, Path(min_length=1, max_length=255)],
) -> Response:
    """Delete one concrete index (system indices, wildcards and _all are 403)."""
    await opensearch.delete_index(name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- queries ------------------------------------------------------------------


@router.post("/postgres/query", response_model=PostgresQueryResponse)
async def query_postgres(payload: PostgresQueryRequest) -> PostgresQueryResponse:
    return await postgres.query(payload.query, payload.database)


@router.post("/redis/query", response_model=RedisQueryResponse)
async def query_redis(payload: RedisQueryRequest) -> RedisQueryResponse:
    """Run one Redis command; destructive ones need ``confirm: true``."""
    return await redis.query(payload.command, payload.args, payload.confirm)


@router.post("/mongodb/query", response_model=MongoQueryResponse)
async def query_mongodb(
    payload: MongoQueryRequest,
) -> MongoNamesResult | MongoFindResult | MongoCountResult:
    match payload.action:
        case "list_databases":
            return await mongodb.list_databases()
        case "list_collections":
            return await mongodb.list_collections(payload.params.database)
        case "find":
            return await mongodb.find(payload.params)
        case "count":
            p = payload.params
            return await mongodb.count(p.database, p.collection, p.filter)


@router.post("/rustfs/query", response_model=RustFSQueryResponse)
async def query_rustfs(
    payload: RustFSQueryRequest,
) -> RustFSBucketsResult | RustFSObjectsResult | RustFSStatResult:
    match payload.action:
        case "list_buckets":
            return await rustfs.list_buckets()
        case "list_objects":
            return await rustfs.list_objects(payload.params)
        case "stat_object":
            return await rustfs.stat_object(
                payload.params.bucket, payload.params.object_name
            )


@router.post("/qdrant/query", response_model=QdrantQueryResponse)
async def query_qdrant(
    payload: QdrantQueryRequest,
) -> (
    QdrantCollectionsResult
    | QdrantCollectionResult
    | QdrantScrollResult
    | QdrantSearchResult
):
    match payload.action:
        case "list_collections":
            return await qdrant.list_collections()
        case "collection_info":
            return await qdrant.collection_info(payload.params.collection)
        case "scroll":
            return await qdrant.scroll(payload.params)
        case "search":
            return await qdrant.search(payload.params)


@router.post("/neo4j/query", response_model=Neo4jQueryResponse)
async def query_neo4j(
    payload: Neo4jQueryRequest,
) -> Neo4jNamesResult | Neo4jNodeCountsResult | Neo4jCypherResult:
    match payload.action:
        case "list_labels" | "list_relationship_types":
            return await neo4j.list_names(payload.action)
        case "node_counts":
            return await neo4j.node_counts()
        case "run_cypher":
            return await neo4j.run_cypher(payload.params)


@router.post("/opensearch/query", response_model=OpenSearchQueryResponse)
async def query_opensearch(
    payload: OpenSearchQueryRequest,
) -> (
    OpenSearchHealthResult
    | OpenSearchIndicesResult
    | OpenSearchIndexInfoResult
    | OpenSearchHitsResult
    | OpenSearchSuggestResult
):
    match payload.action:
        case "cluster_health":
            health: OpenSearchHealthResult = await opensearch.cluster_health()
            return health
        case "list_indices":
            indices: OpenSearchIndicesResult = await opensearch.list_indices()
            return indices
        case "index_info":
            info: OpenSearchIndexInfoResult = await opensearch.index_info(
                payload.params.index
            )
            return info
        case "search":
            hits: OpenSearchHitsResult = await opensearch.search(payload.params)
            return hits
        case "knn_search":
            return await opensearch.knn_search(payload.params)
        case "suggest":
            suggested: OpenSearchSuggestResult = await opensearch.suggest(
                payload.params
            )
            return suggested
