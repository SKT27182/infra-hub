"""Request and response models for the postgres service."""

from typing import Literal

from pydantic import BaseModel, Field, JsonValue

from app.schemas import InfoBase, Model
from app.validators import PostgresDatabaseName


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


class PostgresInfoResponse(BaseModel):
    name: Literal["postgres"]
    info: PostgresInfo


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
