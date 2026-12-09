"""Request and response models for the mongodb service."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue

from app.schemas import InfoBase, Model, NoParams
from app.validators import MongoCollectionName, MongoDatabaseName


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


class MongoInfoResponse(BaseModel):
    name: Literal["mongodb"]
    info: MongoInfo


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
