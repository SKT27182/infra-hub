"""Services module - Modular service handlers."""

from app.schemas import ServiceStatus

from .base import BaseService
from .mongodb import MongoDBService
from .neo4j import Neo4jService
from .opensearch import OpenSearchService
from .postgres import PostgresService
from .qdrant import QdrantService
from .redis import RedisService
from .rustfs import RustFSService

__all__ = [
    "BaseService",
    "ServiceStatus",
    "PostgresService",
    "RedisService",
    "MongoDBService",
    "QdrantService",
    "RustFSService",
    "Neo4jService",
    "OpenSearchService",
]
