"""The registry of managed services (single instance each, pooled clients)."""

from .base import BaseService
from .mongodb import MongoDBService
from .neo4j import Neo4jService
from .opensearch import OpenSearchService
from .postgres import PostgresService
from .qdrant import QdrantService
from .redis import RedisService
from .rustfs import RustFSService

postgres = PostgresService()
redis = RedisService()
rustfs = RustFSService()
mongodb = MongoDBService()
qdrant = QdrantService()
neo4j = Neo4jService()
opensearch = OpenSearchService()

SERVICES: dict[str, BaseService] = {
    "postgres": postgres,
    "redis": redis,
    "rustfs": rustfs,
    "mongodb": mongodb,
    "qdrant": qdrant,
    "neo4j": neo4j,
    "opensearch": opensearch,
}


async def close_all() -> None:
    """Close every pooled client (application shutdown)."""
    for service in SERVICES.values():
        await service.close()
