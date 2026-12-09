"""Adapter unit tests with fake drivers (no live services needed)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from minio.error import S3Error

from app.config import settings
from app.errors import (
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceInputError,
    UpstreamError,
)
from app.services.rustfs import RustFSService


def _s3(code: str) -> S3Error:
    return S3Error(MagicMock(), code, code, "r", "rid", "hid")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("op", "code", "expected"),
    [
        ("create", "BucketAlreadyOwnedByYou", ResourceConflictError),
        ("create", "BucketAlreadyExists", ResourceConflictError),
        ("create", "InvalidBucketName", ServiceInputError),
        ("create", "AccessDenied", UpstreamError),
        ("drop", "NoSuchBucket", ResourceNotFoundError),
        ("drop", "BucketNotEmpty", ResourceConflictError),
    ],
)
async def test_rustfs_s3_errors_are_mapped(
    monkeypatch: pytest.MonkeyPatch, op: str, code: str, expected: type[Exception]
) -> None:
    service = RustFSService()
    fake = SimpleNamespace(
        bucket_exists=MagicMock(return_value=False),
        make_bucket=MagicMock(side_effect=_s3(code)),
        remove_bucket=MagicMock(side_effect=_s3(code)),
    )
    monkeypatch.setattr(service, "_get_client", lambda: fake)
    action = service.create_bucket if op == "create" else service.drop_bucket
    with pytest.raises(expected):
        await action("ih-test-bucket")


def test_rustfs_client_has_timeouts_and_no_retries() -> None:
    service = RustFSService()
    client = service._get_client()
    assert service._get_client() is client
    pool = client._http
    assert pool.connection_pool_kw["retries"].total == 0
    assert pool.connection_pool_kw["timeout"].connect_timeout == (
        settings.service_request_timeout_seconds
    )


@pytest.mark.asyncio
async def test_rustfs_existing_bucket_is_a_conflict_even_if_the_server_says_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = RustFSService()
    fake = SimpleNamespace(
        bucket_exists=MagicMock(return_value=True), make_bucket=MagicMock()
    )
    monkeypatch.setattr(service, "_get_client", lambda: fake)
    with pytest.raises(ResourceConflictError):
        await service.create_bucket("ih-test-bucket")
    fake.make_bucket.assert_not_called()
