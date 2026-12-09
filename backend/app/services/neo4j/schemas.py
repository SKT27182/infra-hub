"""Request and response models for the neo4j service."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue

from app.schemas import InfoBase, Model, NoParams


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


class Neo4jInfoResponse(BaseModel):
    name: Literal["neo4j"]
    info: Neo4jInfo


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
