"""Resource-name validation shared by routers and request models (422 on failure)."""

import ipaddress
import re
from typing import Annotated

from pydantic import AfterValidator

DATABASE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,62}$")
BUCKET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
QDRANT_COLLECTION_RE = re.compile(r"^[A-Za-z0-9_-]{1,255}$")
CONTAINER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
MONGO_FORBIDDEN = set('/\\. "$*<>:|?\x00')
OPENSEARCH_FORBIDDEN = set('\\/*?"<>| ,#:')


def postgres_database_name(value: str) -> str:
    """PostgreSQL database name (letters, digits, ``_`` and ``-``; max 63)."""
    if not DATABASE_NAME_RE.fullmatch(value):
        raise ValueError("invalid PostgreSQL database name")
    return value


def bucket_name(value: str) -> str:
    """S3 bucket name rules (3-63; lowercase, digits, hyphen, dot)."""
    if (
        not 3 <= len(value) <= 63
        or not BUCKET_NAME_RE.fullmatch(value)
        or ".." in value
        or ".-" in value
        or "-." in value
    ):
        raise ValueError("invalid bucket name")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return value
    raise ValueError("bucket name must not be formatted as an IP address")


def mongo_database_name(value: str) -> str:
    """MongoDB database name (1-63 characters, no reserved characters)."""
    if not 1 <= len(value) <= 63 or any(ch in MONGO_FORBIDDEN for ch in value):
        raise ValueError("invalid MongoDB database name")
    return value


def mongo_collection_name(value: str) -> str:
    """MongoDB collection name (non-empty, no null byte or ``$`` prefix)."""
    if not value or len(value) > 255 or "\x00" in value or value.startswith("system."):
        raise ValueError("invalid MongoDB collection name")
    if value.startswith("$"):
        raise ValueError("invalid MongoDB collection name")
    return value


def qdrant_collection_name(value: str) -> str:
    """Qdrant collection name (1-255 of ``A-Za-z0-9_-``)."""
    if not QDRANT_COLLECTION_RE.fullmatch(value):
        raise ValueError("invalid Qdrant collection name")
    return value


def opensearch_index_name(value: str) -> str:
    """Concrete OpenSearch index name (no wildcards, lists or odd characters)."""
    if (
        not value
        or len(value.encode("utf-8")) > 255
        or value != value.lower()
        or value in {".", ".."}
        or value[0] in "-_+"
        or any(ch in OPENSEARCH_FORBIDDEN for ch in value)
    ):
        raise ValueError("invalid OpenSearch index name")
    return value


def container_identifier(value: str) -> str:
    """Docker container id or name."""
    if not CONTAINER_ID_RE.fullmatch(value):
        raise ValueError("invalid container identifier")
    return value


PostgresDatabaseName = Annotated[str, AfterValidator(postgres_database_name)]
BucketName = Annotated[str, AfterValidator(bucket_name)]
MongoDatabaseName = Annotated[str, AfterValidator(mongo_database_name)]
MongoCollectionName = Annotated[str, AfterValidator(mongo_collection_name)]
QdrantCollectionName = Annotated[str, AfterValidator(qdrant_collection_name)]
OpenSearchIndexName = Annotated[str, AfterValidator(opensearch_index_name)]
ContainerIdentifier = Annotated[str, AfterValidator(container_identifier)]
