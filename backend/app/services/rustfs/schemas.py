"""Request and response models for the rustfs service."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas import InfoBase, Model, NoParams
from app.validators import BucketName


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


class RustFSInfoResponse(BaseModel):
    name: Literal["rustfs"]
    info: RustFSInfo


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
