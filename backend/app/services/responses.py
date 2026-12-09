"""Response unions combining the per-service API models."""

from typing import Annotated

from pydantic import Field

from app.services.mongodb.schemas import MongoInfoResponse
from app.services.neo4j.schemas import Neo4jInfoResponse
from app.services.opensearch.schemas import OpenSearchInfoResponse
from app.services.postgres.schemas import PostgresInfoResponse
from app.services.qdrant.schemas import QdrantInfoResponse
from app.services.redis.schemas import RedisInfoResponse
from app.services.rustfs.schemas import RustFSInfoResponse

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
