"""
RustFS S3-compatible object storage service implementation.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

import urllib3
from minio import Minio
from minio.error import S3Error

from app.config import settings
from app.errors import ResourceConflictError, ResourceNotFoundError, ServiceInputError
from app.services.rustfs.schemas import (
    BucketInfo,
    RustFSBucketEntry,
    RustFSBucketsResult,
    RustFSConnection,
    RustFSInfo,
    RustFSListObjectsParams,
    RustFSObjectEntry,
    RustFSObjectsResult,
    RustFSStatEntry,
    RustFSStatResult,
)

from ..admin_access import admin_access_block
from ..base import BaseService

logger = logging.getLogger(__name__)

MAX_BUCKETS = 500


class RustFSService(BaseService):
    """RustFS object storage service."""

    name = settings.rustfs_service_name
    display_name = settings.rustfs_display_name
    container_name = settings.rustfs_container_name
    admin_url = settings.rustfs_admin_url

    @property
    def connection_url(self) -> str:
        return f"http://{settings.service_public_host}:{settings.rustfs_api_port}"

    def __init__(self) -> None:
        self._client: Minio | None = None

    def _get_client(self) -> Minio:
        """One long-lived client with hard connect/read timeouts and no retries."""
        if self._client is None:
            timeout = settings.service_request_timeout_seconds
            http = urllib3.PoolManager(
                timeout=urllib3.Timeout(connect=timeout, read=timeout),
                retries=urllib3.Retry(total=0, raise_on_redirect=False),
                maxsize=5,
            )
            self._client = Minio(
                settings.rustfs_endpoint.address,
                access_key=settings.rustfs_access_key,
                secret_key=settings.rustfs_secret_key.get_secret_value(),
                secure=False,
                http_client=http,
            )
        return self._client

    async def close(self) -> None:
        self._client = None

    async def _call[T](self, func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """Run a blocking SDK call in a worker thread."""
        return await asyncio.to_thread(func, *args, **kwargs)

    async def get_info(self) -> RustFSInfo:
        """Buckets and connection details."""
        async with self.upstream():
            buckets = await self._call(self._get_client().list_buckets)
        return RustFSInfo(
            status=await asyncio.to_thread(self.get_status),
            admin_access=admin_access_block(
                url=settings.rustfs_admin_url,
                instructions=[
                    "Open the RustFS Console in your browser.",
                    "Sign in with RUSTFS_ACCESS_KEY and RUSTFS_SECRET_KEY from the root .env.",  # pragma: allowlist secret
                ],
                login={
                    "username": settings.rustfs_access_key,
                    "password_env": "RUSTFS_SECRET_KEY",  # pragma: allowlist secret
                },
            ),
            connection=RustFSConnection(
                url=self.connection_url,
                access_key=settings.rustfs_access_key,
                secret_key_env="RUSTFS_SECRET_KEY",  # pragma: allowlist secret
            ),
            buckets=[
                BucketInfo(
                    name=b.name,
                    creation_date=(
                        b.creation_date.isoformat() if b.creation_date else None
                    ),
                )
                for b in buckets[:MAX_BUCKETS]
            ],
            buckets_truncated=len(buckets) > MAX_BUCKETS,
        )

    async def overview_metric(self) -> tuple[str, int]:
        async with self.upstream(3.0):
            buckets = await self._call(self._get_client().list_buckets)
        return "buckets", len(buckets)

    async def create_bucket(self, name: str) -> None:
        """Create a bucket; 409 if it exists."""
        async with self.upstream():
            client = self._get_client()
            try:
                # RustFS answers 200 for PUT on an existing bucket (no
                # BucketAlreadyOwnedByYou), so check explicitly to keep 409.
                if await self._call(client.bucket_exists, name):
                    raise ResourceConflictError("Bucket already exists")
                await self._call(client.make_bucket, name)
            except S3Error as exc:
                if exc.code in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                    raise ResourceConflictError("Bucket already exists") from None
                if exc.code == "InvalidBucketName":
                    raise ServiceInputError("Invalid bucket name") from None
                raise

    async def drop_bucket(self, name: str) -> None:
        """Remove an empty bucket; 404 if absent, 409 if it still has objects."""
        async with self.upstream():
            try:
                await self._call(self._get_client().remove_bucket, name)
            except S3Error as exc:
                if exc.code == "NoSuchBucket":
                    raise ResourceNotFoundError("Bucket not found") from None
                if exc.code == "BucketNotEmpty":
                    raise ResourceConflictError("Bucket is not empty") from None
                raise

    async def list_buckets(self) -> RustFSBucketsResult:
        async with self.upstream():
            buckets = await self._call(self._get_client().list_buckets)
        return RustFSBucketsResult(
            result=[
                RustFSBucketEntry(
                    name=b.name,
                    creation_date=(
                        b.creation_date.isoformat() if b.creation_date else None
                    ),
                )
                for b in buckets[:MAX_BUCKETS]
            ],
            truncated=len(buckets) > MAX_BUCKETS,
        )

    async def list_objects(
        self, params: RustFSListObjectsParams
    ) -> RustFSObjectsResult:
        client = self._get_client()

        def collect() -> list[RustFSObjectEntry]:
            found: list[RustFSObjectEntry] = []
            iterator = client.list_objects(
                params.bucket,
                prefix=params.prefix or None,
                recursive=params.recursive,
                start_after=params.cursor or None,
            )
            for obj in iterator:
                found.append(
                    RustFSObjectEntry(
                        name=obj.object_name or "",
                        size=obj.size,
                        last_modified=(
                            obj.last_modified.isoformat() if obj.last_modified else None
                        ),
                        etag=obj.etag,
                    )
                )
                if len(found) > params.limit:
                    break
            return found

        async with self.upstream():
            try:
                objects = await asyncio.to_thread(collect)
            except S3Error as exc:
                if exc.code == "NoSuchBucket":
                    raise ResourceNotFoundError("Bucket not found") from None
                raise
        page = objects[: params.limit]
        more = len(objects) > params.limit
        return RustFSObjectsResult(
            result=page,
            count=len(page),
            page_size=params.limit,
            truncated=more,
            next_cursor=page[-1].name if more and page else None,
        )

    async def stat_object(self, bucket: str, object_name: str) -> RustFSStatResult:
        async with self.upstream():
            try:
                stat = await self._call(
                    self._get_client().stat_object, bucket, object_name
                )
            except S3Error as exc:
                if exc.code in {"NoSuchBucket", "NoSuchKey", "NoSuchObject"}:
                    raise ResourceNotFoundError("Bucket or object not found") from None
                raise
        return RustFSStatResult(
            result=RustFSStatEntry(
                name=object_name,
                size=stat.size,
                etag=stat.etag,
                content_type=stat.content_type,
                last_modified=(
                    stat.last_modified.isoformat() if stat.last_modified else None
                ),
            )
        )
