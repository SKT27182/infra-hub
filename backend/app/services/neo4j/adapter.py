"""
Neo4j graph database service implementation.
"""

import asyncio
import json
import logging
from typing import Any

from neo4j import AsyncDriver, AsyncGraphDatabase
from neo4j.exceptions import ClientError, TransientError
from pydantic import JsonValue

from app.config import settings
from app.errors import ServiceInputError, UpstreamTimeoutError
from app.serialization import MAX_PAYLOAD_BYTES, to_json_safe
from app.services.neo4j.schemas import (
    Neo4jConnection,
    Neo4jCypherParams,
    Neo4jCypherResult,
    Neo4jInfo,
    Neo4jLabelCount,
    Neo4jNamesResult,
    Neo4jNodeCountsResult,
)

from ..admin_access import admin_access_block
from ..base import BaseService

logger = logging.getLogger(__name__)

TRANSACTION_TIMEOUT_SECONDS = 10.0
LIST_LIMIT = 500


class Neo4jService(BaseService):
    """Neo4j graph database service."""

    name = settings.neo4j_service_name
    display_name = settings.neo4j_display_name
    container_name = settings.neo4j_container_name
    admin_url = settings.neo4j_admin_url

    @property
    def connection_url(self) -> str:
        return settings.neo4j_bolt_uri

    def __init__(self) -> None:
        self._driver: AsyncDriver | None = None

    def _bolt_uri(self) -> str:
        return f"bolt://{settings.neo4j_endpoint.address}"

    def _get_driver(self) -> AsyncDriver:
        """One long-lived driver (it owns the connection pool)."""
        if self._driver is None:
            self._driver = AsyncGraphDatabase.driver(
                self._bolt_uri(),
                auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
                connection_timeout=settings.service_request_timeout_seconds,
                max_connection_pool_size=5,
            )
        return self._driver

    async def close(self) -> None:
        driver, self._driver = self._driver, None
        if driver is not None:
            await driver.close()

    async def _names(self, cypher: str, key: str) -> list[str]:
        async with self._get_driver().session() as session:
            result = await session.run(cypher)
            return [str(record[key]) async for record in result][:LIST_LIMIT]

    async def _count(self, cypher: str) -> int:
        async with self._get_driver().session() as session:
            result = await session.run(cypher)
            record = await result.single()
            return int(record["count"]) if record else 0

    async def get_info(self) -> Neo4jInfo:
        """Labels, relationship types and graph size."""
        async with self.upstream(settings.service_request_timeout_seconds * 2):
            labels = await self._names(
                "CALL db.labels() YIELD label RETURN label", "label"
            )
            relationship_types = await self._names(
                "CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType",
                "relationshipType",
            )
            nodes = await self._count("MATCH (n) RETURN count(n) AS count")
            relationships = await self._count(
                "MATCH ()-[r]->() RETURN count(r) AS count"
            )
        return Neo4jInfo(
            status=await asyncio.to_thread(self.get_status),
            admin_access=admin_access_block(
                url=settings.neo4j_admin_url,
                instructions=[
                    "Open Neo4j Browser for interactive graph visualization.",
                    "Sign in with NEO4J_USER and NEO4J_PASSWORD from the root .env.",
                    "Use the Bolt URI for app connections.",
                ],
                login={"username_env": "NEO4J_USER", "password_env": "NEO4J_PASSWORD"},
            ),
            connection=Neo4jConnection(
                url=settings.neo4j_admin_url,
                http_url=settings.neo4j_admin_url,
                bolt_uri=settings.neo4j_bolt_uri,
                user=settings.neo4j_user,
            ),
            labels=labels,
            relationship_types=relationship_types,
            node_count=nodes,
            relationship_count=relationships,
        )

    async def overview_metric(self) -> tuple[str, int]:
        async with self.upstream(3.0):
            return "nodes", await self._count("MATCH (n) RETURN count(n) AS count")

    async def list_names(self, action: str) -> Neo4jNamesResult:
        async with self.upstream():
            if action == "list_labels":
                names = await self._names(
                    "CALL db.labels() YIELD label RETURN label", "label"
                )
            else:
                names = await self._names(
                    "CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType",
                    "relationshipType",
                )
        return Neo4jNamesResult(
            action=(
                "list_labels" if action == "list_labels" else "list_relationship_types"
            ),
            result=names,
            count=len(names),
        )

    async def node_counts(self) -> Neo4jNodeCountsResult:
        async with self.upstream(), self._get_driver().session() as session:
            result = await session.run(
                "MATCH (n) UNWIND labels(n) AS label "
                "RETURN label, count(*) AS count ORDER BY count DESC LIMIT 500"
            )
            rows = [
                Neo4jLabelCount(label=str(r["label"]), count=int(r["count"]))
                async for r in result
            ]
        return Neo4jNodeCountsResult(result=rows, count=len(rows))

    async def run_cypher(self, params: Neo4jCypherParams) -> Neo4jCypherResult:
        """Run one statement in a single explicit transaction (NO automatic retry).

        ``execute_write`` would transparently re-run the transaction on transient
        errors, which can apply a user's write twice. Here the transaction has a
        server-side timeout, is rolled back on any failure (including task
        cancellation) and is never retried.
        """
        limit = params.limit
        async with (
            self.upstream(TRANSACTION_TIMEOUT_SECONDS + 5),
            self._get_driver().session() as session,
        ):
            tx = await session.begin_transaction(timeout=TRANSACTION_TIMEOUT_SECONDS)
            try:
                result = await tx.run(params.cypher, params.params)
                columns = list(result.keys())
                rows: list[dict[str, JsonValue]] = []
                size = 0
                truncated = False
                async for record in result:
                    if len(rows) >= limit:
                        truncated = True
                        break
                    row = {k: to_json_safe(v) for k, v in record.data().items()}
                    size += len(json.dumps(row))
                    if size > MAX_PAYLOAD_BYTES:
                        truncated = True
                        break
                    rows.append(row)
                await result.consume()
                await tx.commit()
            except ClientError as exc:
                await self._rollback(tx)
                if "Timeout" in str(exc.code) or "TransactionTimedOut" in str(exc.code):
                    raise UpstreamTimeoutError("Query timed out") from None
                raise ServiceInputError(
                    f"Neo4j rejected the query: {str(exc.message)[:300]}"
                ) from None
            except TransientError:
                await self._rollback(tx)
                raise
            except BaseException:
                await self._rollback(tx)
                raise
        return Neo4jCypherResult(
            columns=columns, result=rows, count=len(rows), truncated=truncated
        )

    @staticmethod
    async def _rollback(tx: Any) -> None:
        try:
            await asyncio.shield(tx.rollback())
        except Exception:  # noqa: BLE001 - best effort cleanup
            logger.debug("Neo4j rollback failed")
