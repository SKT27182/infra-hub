"""Request and response models for the services API (fully typed OpenAPI)."""

import json
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictFloat,
    StrictInt,
    model_validator,
)

from app.validators import (
    BucketName,
    MongoCollectionName,
    MongoDatabaseName,
    OpenSearchIndexName,
    PostgresDatabaseName,
    QdrantCollectionName,
)

MAX_BODY_BYTES = 256 * 1024
MAX_VECTOR_DIMENSIONS = 65_536


class Model(BaseModel):
    """Base for request models: reject unknown fields."""

    model_config = ConfigDict(extra="forbid")


# --- shared building blocks --------------------------------------------------


class ResourceCreated(BaseModel):
    """Body of a 201 response for create endpoints."""

    name: str


class AdminAccess(BaseModel):
    """How to reach the service's admin UI."""

    url: str
    instructions: list[str]
    api_key_required: bool = False
    login: dict[str, str] | None = None


class AdminContainerStatus(BaseModel):
    """Runtime status for a detachable admin UI container."""

    container_name: str
    running: bool
    healthy: bool
    status: str = "unknown"


class ServiceStatus(BaseModel):
    """Docker-derived status of one managed service."""

    name: str
    display_name: str
    running: bool
    healthy: bool
    container_id: str | None = None
    container_name: str | None = None
    status: str = "unknown"
    ports: list[str] = []
    admin_url: str | None = None
    admin: AdminContainerStatus | None = None


class ServiceListResponse(BaseModel):
    services: list[ServiceStatus]
    total: int
    healthy: int
    unhealthy: int


class ServiceHealthDetails(BaseModel):
    status: str
    running: bool


class ServiceHealthResponse(BaseModel):
    healthy: bool
    message: str
    details: ServiceHealthDetails


class ContainerActionResult(BaseModel):
    name: str
    state: str
    healthy: bool
    health: str


class ServiceActionResponse(BaseModel):
    success: bool
    action: Literal["start", "stop", "restart"]
    service: str
    containers: list[ContainerActionResult]
    message: str


class ServiceLogsResponse(BaseModel):
    service: str
    logs: str
    lines: int


class PublishedPort(BaseModel):
    """A container port published on the host (a real Docker port binding)."""

    host_ip: str
    host_port: int
    container_port: int
    protocol: str


class ContainerSummary(BaseModel):
    id: str
    name: str
    image: str
    status: str
    state: str
    created: str | None
    ports: list[str]
    published: list[PublishedPort]
    labels: dict[str, str]


class ContainerHealthItem(BaseModel):
    name: str
    status: str
    healthy: bool
    id: str


class ContainersHealthResponse(BaseModel):
    """Overall health ignores stopped on-demand admin UIs (reported separately)."""

    status: Literal["healthy", "unhealthy"]
    containers: list[ContainerHealthItem]
    on_demand: list[ContainerHealthItem]


class LiveResponse(BaseModel):
    status: Literal["ok"]
    version: str


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "fail"]]


class OverviewMetric(BaseModel):
    label: str
    value: int | None


class ServiceOverview(BaseModel):
    name: str
    display_name: str
    status: ServiceStatus
    metric: OverviewMetric
    version: str | None
    connection_url: str | None


class ServicesOverviewResponse(BaseModel):
    services: list[ServiceOverview]


# --- /info payloads ------------------------------------------------------------


class InfoBase(BaseModel):
    status: ServiceStatus
    admin_access: AdminAccess


class PostgresConnection(BaseModel):
    url: str
    host: str
    port: int
    user: str
    password_env: str


class PostgresDatabaseInfo(BaseModel):
    name: str
    size: int
    protected: bool


class PostgresInfo(InfoBase):
    connection: PostgresConnection
    databases: list[PostgresDatabaseInfo]
    databases_truncated: bool
    active_connections: int
    max_connections: int
    version: str


class RedisConnection(BaseModel):
    url: str
    host: str
    port: int


class RedisMemory(BaseModel):
    used: str | None
    peak: str | None


class RedisInfo(InfoBase):
    connection: RedisConnection
    memory: RedisMemory
    total_keys: int
    connected_clients: int
    blocked_clients: int
    redis_version: str
    uptime_seconds: int


class MongoConnection(BaseModel):
    url: str


class MongoDatabaseInfo(BaseModel):
    name: str
    size: int
    collections: int
    protected: bool


class MongoInfo(InfoBase):
    connection: MongoConnection
    databases: list[MongoDatabaseInfo]
    databases_truncated: bool
    total_collections: int
    version: str


class RustFSConnection(BaseModel):
    url: str
    access_key: str
    secret_key_env: str


class BucketInfo(BaseModel):
    name: str
    creation_date: str | None


class RustFSInfo(InfoBase):
    connection: RustFSConnection
    buckets: list[BucketInfo]
    buckets_truncated: bool


class QdrantConnection(BaseModel):
    url: str
    host: str
    port: int


class QdrantCollectionInfo(BaseModel):
    name: str
    indexed_vectors: int | None = None
    points: int | None = None
    error: str | None = None


class QdrantInfo(InfoBase):
    connection: QdrantConnection
    collections: list[QdrantCollectionInfo]
    total_collections: int
    collections_truncated: bool


class Neo4jConnection(BaseModel):
    url: str
    http_url: str
    bolt_uri: str
    user: str


class Neo4jInfo(InfoBase):
    connection: Neo4jConnection
    labels: list[str]
    relationship_types: list[str]
    node_count: int
    relationship_count: int


class OpenSearchConnection(BaseModel):
    url: str
    host: str
    port: int
    dashboards_url: str


class OpenSearchCluster(BaseModel):
    name: str | None
    status: str | None
    number_of_nodes: int | None
    active_shards: int | None


class OpenSearchIndexSummary(BaseModel):
    name: str
    docs_count: int
    store_size: str | None
    health: str | None
    status: str | None
    protected: bool


class OpenSearchInfo(InfoBase):
    connection: OpenSearchConnection
    cluster: OpenSearchCluster
    indices: list[OpenSearchIndexSummary]
    total_indices: int
    indices_truncated: bool


class PostgresInfoResponse(BaseModel):
    name: Literal["postgres"]
    info: PostgresInfo


class RedisInfoResponse(BaseModel):
    name: Literal["redis"]
    info: RedisInfo


class MongoInfoResponse(BaseModel):
    name: Literal["mongodb"]
    info: MongoInfo


class RustFSInfoResponse(BaseModel):
    name: Literal["rustfs"]
    info: RustFSInfo


class QdrantInfoResponse(BaseModel):
    name: Literal["qdrant"]
    info: QdrantInfo


class Neo4jInfoResponse(BaseModel):
    name: Literal["neo4j"]
    info: Neo4jInfo


class OpenSearchInfoResponse(BaseModel):
    name: Literal["opensearch"]
    info: OpenSearchInfo


ServiceInfoResponse = Annotated[
    PostgresInfoResponse
    | RedisInfoResponse
    | MongoInfoResponse
    | RustFSInfoResponse
    | QdrantInfoResponse
    | Neo4jInfoResponse
    | OpenSearchInfoResponse,
    Field(discriminator="name"),
]


# --- query requests and results -------------------------------------------------


def _vector_ok(values: list[float]) -> list[float]:
    return values


Vector = Annotated[
    list[Annotated[StrictInt | StrictFloat, Field(allow_inf_nan=False)]],
    Field(min_length=1, max_length=MAX_VECTOR_DIMENSIONS),
    AfterValidator(_vector_ok),
]


def _bounded_json(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    if len(json.dumps(value).encode("utf-8")) > MAX_BODY_BYTES:
        raise ValueError("body exceeds 256 KiB")
    return value


BoundedObject = Annotated[dict[str, JsonValue], AfterValidator(_bounded_json)]


class NoParams(Model):
    pass


# PostgreSQL
class PostgresQueryRequest(Model):
    query: str = Field(min_length=1, max_length=1_000_000)
    database: PostgresDatabaseName | None = None


class PostgresQueryResponse(BaseModel):
    database: str
    command: str | None
    row_count: int
    truncated: bool
    truncation_reason: str | None = None
    columns: list[str]
    rows: list[dict[str, JsonValue]]


# Redis
RedisArg = Annotated[str | StrictInt | StrictFloat, Field(union_mode="left_to_right")]


class RedisQueryRequest(Model):
    command: str = Field(min_length=1, max_length=128, pattern=r"^\S+( \S+)*$")
    args: list[RedisArg] = Field(default_factory=list, max_length=1000)
    confirm: bool = False

    @model_validator(mode="after")
    def _arg_sizes(self) -> RedisQueryRequest:
        for arg in self.args:
            if len(str(arg).encode("utf-8")) > 64 * 1024:
                raise ValueError("each argument must be at most 64 KiB")
        return self


class RedisQueryResponse(BaseModel):
    result: JsonValue


# MongoDB
class MongoListDatabasesRequest(Model):
    action: Literal["list_databases"]
    params: NoParams = Field(default_factory=NoParams)


class MongoDatabaseParams(Model):
    database: MongoDatabaseName


class MongoListCollectionsRequest(Model):
    action: Literal["list_collections"]
    params: MongoDatabaseParams


SortDirection = Literal[1, -1]


class MongoFindParams(Model):
    database: MongoDatabaseName
    collection: MongoCollectionName
    filter: dict[str, JsonValue] = Field(default_factory=dict)
    projection: dict[str, JsonValue] | None = None
    sort: dict[str, SortDirection] | list[tuple[str, SortDirection]] | None = None
    limit: int = Field(default=20, ge=1, le=500)
    offset: int = Field(default=0, ge=0, le=1_000_000)


class MongoFindRequest(Model):
    action: Literal["find"]
    params: MongoFindParams


class MongoCountParams(Model):
    database: MongoDatabaseName
    collection: MongoCollectionName
    filter: dict[str, JsonValue] = Field(default_factory=dict)


class MongoCountRequest(Model):
    action: Literal["count"]
    params: MongoCountParams


MongoQueryRequest = Annotated[
    MongoListDatabasesRequest
    | MongoListCollectionsRequest
    | MongoFindRequest
    | MongoCountRequest,
    Field(discriminator="action"),
]


class MongoNamesResult(BaseModel):
    action: Literal["list_databases", "list_collections"]
    result: list[str]
    count: int


class MongoFindResult(BaseModel):
    action: Literal["find"] = "find"
    result: list[dict[str, JsonValue]]
    count: int
    offset: int
    page_size: int
    truncated: bool
    next_offset: int | None


class MongoCountResult(BaseModel):
    action: Literal["count"] = "count"
    result: int


MongoQueryResponse = Annotated[
    MongoNamesResult | MongoFindResult | MongoCountResult, Field(discriminator="action")
]


# RustFS
class RustFSListBucketsRequest(Model):
    action: Literal["list_buckets"]
    params: NoParams = Field(default_factory=NoParams)


class RustFSListObjectsParams(Model):
    bucket: BucketName
    prefix: str = Field(default="", max_length=1024)
    cursor: str = Field(default="", max_length=1024)
    recursive: bool = True
    limit: int = Field(default=100, ge=1, le=500)


class RustFSListObjectsRequest(Model):
    action: Literal["list_objects"]
    params: RustFSListObjectsParams


class RustFSStatParams(Model):
    bucket: BucketName
    object_name: str = Field(min_length=1, max_length=1024)


class RustFSStatRequest(Model):
    action: Literal["stat_object"]
    params: RustFSStatParams


RustFSQueryRequest = Annotated[
    RustFSListBucketsRequest | RustFSListObjectsRequest | RustFSStatRequest,
    Field(discriminator="action"),
]


class RustFSBucketEntry(BaseModel):
    name: str
    creation_date: str | None


class RustFSBucketsResult(BaseModel):
    action: Literal["list_buckets"] = "list_buckets"
    result: list[RustFSBucketEntry]
    truncated: bool


class RustFSObjectEntry(BaseModel):
    name: str
    size: int | None
    last_modified: str | None
    etag: str | None


class RustFSObjectsResult(BaseModel):
    action: Literal["list_objects"] = "list_objects"
    result: list[RustFSObjectEntry]
    count: int
    page_size: int
    truncated: bool
    next_cursor: str | None


class RustFSStatEntry(BaseModel):
    name: str
    size: int | None
    etag: str | None
    content_type: str | None
    last_modified: str | None


class RustFSStatResult(BaseModel):
    action: Literal["stat_object"] = "stat_object"
    result: RustFSStatEntry


RustFSQueryResponse = Annotated[
    RustFSBucketsResult | RustFSObjectsResult | RustFSStatResult,
    Field(discriminator="action"),
]


# Qdrant
class QdrantListCollectionsRequest(Model):
    action: Literal["list_collections"]
    params: NoParams = Field(default_factory=NoParams)


class QdrantCollectionParams(Model):
    collection: QdrantCollectionName


class QdrantCollectionInfoRequest(Model):
    action: Literal["collection_info"]
    params: QdrantCollectionParams


class QdrantScrollParams(Model):
    collection: QdrantCollectionName
    limit: int = Field(default=10, ge=1, le=100)
    offset: str | int | None = Field(default=None)
    with_payload: bool = True
    with_vectors: bool = False


class QdrantScrollRequest(Model):
    action: Literal["scroll"]
    params: QdrantScrollParams


class QdrantSearchParams(Model):
    collection: QdrantCollectionName
    vector: Vector
    limit: int = Field(default=5, ge=1, le=100)
    with_payload: bool = True


class QdrantSearchRequest(Model):
    action: Literal["search"]
    params: QdrantSearchParams


QdrantQueryRequest = Annotated[
    QdrantListCollectionsRequest
    | QdrantCollectionInfoRequest
    | QdrantScrollRequest
    | QdrantSearchRequest,
    Field(discriminator="action"),
]


class QdrantCollectionsResult(BaseModel):
    action: Literal["list_collections"] = "list_collections"
    result: list[str]
    truncated: bool


class QdrantCollectionDetail(BaseModel):
    name: str
    status: str | None
    points_count: int | None
    indexed_vectors_count: int | None


class QdrantCollectionResult(BaseModel):
    action: Literal["collection_info"] = "collection_info"
    result: QdrantCollectionDetail


class QdrantPoint(BaseModel):
    id: str
    payload: dict[str, JsonValue] | None
    vector: JsonValue = None


class QdrantScrollResult(BaseModel):
    action: Literal["scroll"] = "scroll"
    result: list[QdrantPoint]
    count: int
    next_page_offset: str | None


class QdrantScoredPoint(BaseModel):
    id: str
    score: float
    payload: dict[str, JsonValue] | None


class QdrantSearchResult(BaseModel):
    action: Literal["search"] = "search"
    result: list[QdrantScoredPoint]
    count: int


QdrantQueryResponse = Annotated[
    QdrantCollectionsResult
    | QdrantCollectionResult
    | QdrantScrollResult
    | QdrantSearchResult,
    Field(discriminator="action"),
]


# Neo4j
class Neo4jListLabelsRequest(Model):
    action: Literal["list_labels"]
    params: NoParams = Field(default_factory=NoParams)


class Neo4jListRelationshipTypesRequest(Model):
    action: Literal["list_relationship_types"]
    params: NoParams = Field(default_factory=NoParams)


class Neo4jNodeCountsRequest(Model):
    action: Literal["node_counts"]
    params: NoParams = Field(default_factory=NoParams)


class Neo4jCypherParams(Model):
    cypher: str = Field(min_length=1, max_length=100_000)
    params: dict[str, JsonValue] = Field(default_factory=dict)
    limit: int = Field(default=100, ge=1, le=500)


class Neo4jRunCypherRequest(Model):
    action: Literal["run_cypher"]
    params: Neo4jCypherParams


Neo4jQueryRequest = Annotated[
    Neo4jListLabelsRequest
    | Neo4jListRelationshipTypesRequest
    | Neo4jNodeCountsRequest
    | Neo4jRunCypherRequest,
    Field(discriminator="action"),
]


class Neo4jNamesResult(BaseModel):
    action: Literal["list_labels", "list_relationship_types"]
    result: list[str]
    count: int


class Neo4jLabelCount(BaseModel):
    label: str
    count: int


class Neo4jNodeCountsResult(BaseModel):
    action: Literal["node_counts"] = "node_counts"
    result: list[Neo4jLabelCount]
    count: int


class Neo4jCypherResult(BaseModel):
    action: Literal["run_cypher"] = "run_cypher"
    columns: list[str]
    result: list[dict[str, JsonValue]]
    count: int
    truncated: bool


Neo4jQueryResponse = Annotated[
    Neo4jNamesResult | Neo4jNodeCountsResult | Neo4jCypherResult,
    Field(discriminator="action"),
]


# OpenSearch
class OpenSearchClusterHealthRequest(Model):
    action: Literal["cluster_health"]
    params: NoParams = Field(default_factory=NoParams)


class OpenSearchListIndicesRequest(Model):
    action: Literal["list_indices"]
    params: NoParams = Field(default_factory=NoParams)


class OpenSearchIndexParams(Model):
    index: OpenSearchIndexName


class OpenSearchIndexInfoRequest(Model):
    action: Literal["index_info"]
    params: OpenSearchIndexParams


class OpenSearchSearchParams(Model):
    index: OpenSearchIndexName
    query: str | None = Field(default=None, max_length=10_000)
    field: str = Field(default="content", min_length=1, max_length=256)
    size: int = Field(default=10, ge=1, le=100)
    body: BoundedObject | None = None

    @model_validator(mode="after")
    def _one_of_query_or_body(self) -> OpenSearchSearchParams:
        if (self.body is None) == (not self.query):
            raise ValueError("provide exactly one of body (Query DSL) or query")
        return self


class OpenSearchSearchRequest(Model):
    action: Literal["search"]
    params: OpenSearchSearchParams


class OpenSearchKnnParams(Model):
    index: OpenSearchIndexName
    vector: Vector
    field: str = Field(default="embedding", min_length=1, max_length=256)
    k: int = Field(default=5, ge=1, le=100)


class OpenSearchKnnRequest(Model):
    action: Literal["knn_search"]
    params: OpenSearchKnnParams


class OpenSearchSuggestParams(Model):
    index: OpenSearchIndexName
    text: str = Field(min_length=1, max_length=1000)
    field: str = Field(default="suggest", min_length=1, max_length=256)
    size: int = Field(default=5, ge=1, le=100)


class OpenSearchSuggestRequest(Model):
    action: Literal["suggest"]
    params: OpenSearchSuggestParams


OpenSearchQueryRequest = Annotated[
    OpenSearchClusterHealthRequest
    | OpenSearchListIndicesRequest
    | OpenSearchIndexInfoRequest
    | OpenSearchSearchRequest
    | OpenSearchKnnRequest
    | OpenSearchSuggestRequest,
    Field(discriminator="action"),
]


class OpenSearchHealthResult(BaseModel):
    action: Literal["cluster_health"] = "cluster_health"
    result: dict[str, JsonValue]


class OpenSearchIndicesResult(BaseModel):
    action: Literal["list_indices"] = "list_indices"
    result: list[OpenSearchIndexSummary]
    count: int
    truncated: bool


class OpenSearchIndexDetail(BaseModel):
    name: str
    stats: dict[str, JsonValue]
    mappings: dict[str, JsonValue]


class OpenSearchIndexInfoResult(BaseModel):
    action: Literal["index_info"] = "index_info"
    result: OpenSearchIndexDetail


class OpenSearchHitsResult(BaseModel):
    action: Literal["search", "knn_search"]
    total: JsonValue
    count: int
    result: list[dict[str, JsonValue]]
    suggest: dict[str, JsonValue] | None = None


class OpenSearchSuggestResult(BaseModel):
    action: Literal["suggest"] = "suggest"
    result: dict[str, JsonValue]


OpenSearchQueryResponse = Annotated[
    OpenSearchHealthResult
    | OpenSearchIndicesResult
    | OpenSearchIndexInfoResult
    | OpenSearchHitsResult
    | OpenSearchSuggestResult,
    Field(discriminator="action"),
]
