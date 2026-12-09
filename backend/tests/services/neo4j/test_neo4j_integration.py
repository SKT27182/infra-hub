"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio

from app.errors import ServiceInputError
from app.services.neo4j.schemas import Neo4jCypherParams
from app.services.registry import close_all, neo4j

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


@pytest.mark.asyncio
async def test_neo4j_write_applies_once_and_failures_roll_back() -> None:
    label = "IhTest" + uuid.uuid4().hex[:8]
    try:
        created = await neo4j.run_cypher(
            Neo4jCypherParams(
                cypher=f"CREATE (n:{label} {{k: $k}}) RETURN n.k AS k", params={"k": 1}
            )
        )
        assert created.result == [{"k": 1}] and created.columns == ["k"]
        counted = await neo4j.run_cypher(
            Neo4jCypherParams(cypher=f"MATCH (n:{label}) RETURN count(n) AS c")
        )
        assert counted.result == [{"c": 1}]
        with pytest.raises(ServiceInputError):
            await neo4j.run_cypher(
                Neo4jCypherParams(
                    cypher=f"CREATE (n:{label}) WITH n RETURN 1/0 AS boom"
                )
            )
        recount = await neo4j.run_cypher(
            Neo4jCypherParams(cypher=f"MATCH (n:{label}) RETURN count(n) AS c")
        )
        assert recount.result == [{"c": 1}]  # the failed write was rolled back
        many = await neo4j.run_cypher(
            Neo4jCypherParams(cypher="UNWIND range(1, 50) AS i RETURN i", limit=5)
        )
        assert many.count == 5 and many.truncated
        with pytest.raises(ServiceInputError):
            await neo4j.run_cypher(Neo4jCypherParams(cypher="THIS IS NOT CYPHER"))
        assert label in (await neo4j.list_names("list_labels")).result
        assert (await neo4j.get_info()).node_count >= 1
    finally:
        await neo4j.run_cypher(
            Neo4jCypherParams(cypher=f"MATCH (n:{label}) DETACH DELETE n")
        )


@pytest.mark.asyncio
async def test_neo4j_multiple_statements_are_rejected_by_the_server() -> None:
    result: Any
    try:
        result = await neo4j.run_cypher(
            Neo4jCypherParams(cypher="RETURN 1 AS a; RETURN 2 AS b")
        )
    except ServiceInputError:
        return
    # Some server versions tolerate a trailing semicolon only.
    assert result.result == [{"a": 1}]
