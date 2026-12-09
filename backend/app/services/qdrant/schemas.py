"""Request and response models for the qdrant service."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue

from app.schemas import InfoBase, Model, NoParams, Vector
from app.validators import QdrantCollectionName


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


class QdrantInfoResponse(BaseModel):
    name: Literal["qdrant"]
    info: QdrantInfo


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
