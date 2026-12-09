"""Request and response models for the opensearch service."""

import json
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, JsonValue, model_validator

from app.schemas import InfoBase, Model, NoParams, Vector
from app.validators import OpenSearchIndexName

MAX_BODY_BYTES = 256 * 1024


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


class OpenSearchInfoResponse(BaseModel):
    name: Literal["opensearch"]
    info: OpenSearchInfo


def _bounded_json(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    if len(json.dumps(value).encode("utf-8")) > MAX_BODY_BYTES:
        raise ValueError("body exceeds 256 KiB")
    return value


BoundedObject = Annotated[dict[str, JsonValue], AfterValidator(_bounded_json)]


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
