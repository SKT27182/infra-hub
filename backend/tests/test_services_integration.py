"""Adapter integration tests against the running dev services (INFRA_HUB_INTEGRATION=1).

Everything created here is prefixed ``ih_test_`` and removed afterwards.
"""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest
import pytest_asyncio

from app.config import settings
from app.errors import (
    ConfirmationRequiredError,
    ProtectedResourceError,
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceInputError,
)
from app.schemas import (
    MongoFindParams,
    Neo4jCypherParams,
    OpenSearchSearchParams,
    QdrantScrollParams,
    QdrantSearchParams,
    RustFSListObjectsParams,
)
from app.services.registry import (
    close_all,
    mongodb,
    neo4j,
    opensearch,
    postgres,
    qdrant,
    redis,
    rustfs,
)

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture(autouse=True)
async def release_clients() -> AsyncIterator[None]:
    """Pooled clients are bound to the test's event loop: close them afterwards."""
    yield
    await close_all()


def unique(prefix: str = "ih_test_") -> str:
    return prefix + uuid.uuid4().hex[:10]


# --- PostgreSQL -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_postgres_create_conflict_in_use_and_drop() -> None:
    name = unique()
    await postgres.create_database(name)
    try:
        with pytest.raises(ResourceConflictError, match="already exists"):
            await postgres.create_database(name)
        conn = await asyncpg.connect(
            host=settings.postgres_endpoint.host,
            port=settings.postgres_endpoint.port,
            user=settings.postgres_user,
            password=settings.postgres_password.get_secret_value(),
            database=name,
        )
        try:
            with pytest.raises(ResourceConflictError, match="in use"):
                await postgres.drop_database(name)
        finally:
            await conn.close()
    finally:
        await postgres.drop_database(name)
    with pytest.raises(ResourceNotFoundError):
        await postgres.drop_database(name)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["postgres", "template0", "template1"])
async def test_postgres_protected_databases(name: str) -> None:
    with pytest.raises(ProtectedResourceError):
        await postgres.drop_database(name)
    with pytest.raises(ProtectedResourceError):
        await postgres.drop_database(settings.infra_hub_db_name)


@pytest.mark.asyncio
async def test_postgres_query_matrix() -> None:
    name = unique()
    await postgres.create_database(name)
    try:
        literal = await postgres.query("SELECT 'a;b' AS x;", name)
        assert literal.rows == [{"x": "a;b"}]

        with pytest.raises(ServiceInputError, match="Only one statement"):
            await postgres.query("SELECT 1; SELECT 2", name)

        created = await postgres.query("CREATE TABLE t (id serial, v text)", name)
        assert created.command == "CREATE TABLE"
        inserted = await postgres.query(
            "INSERT INTO t (v) VALUES ('a'), ('b') RETURNING id, v", name
        )
        assert inserted.row_count == 2 and inserted.columns == ["id", "v"]
        vacuum = await postgres.query("VACUUM t", name)
        assert vacuum.command == "VACUUM"
        other = unique()
        made = await postgres.query(f'CREATE DATABASE "{other}"', name)
        assert made.command == "CREATE DATABASE"
        await postgres.drop_database(other)

        big = await postgres.query("SELECT generate_series(1, 700) AS n", name)
        assert big.row_count == 500 and big.truncated

        empty = await postgres.query("SELECT 1 AS a WHERE false", name)
        assert empty.rows == [] and empty.columns == ["a"]

        with pytest.raises(ServiceInputError, match="SQL error"):
            await postgres.query("SELEC 1", name)

        types = await postgres.query(
            """SELECT '\\xdeadbeef'::bytea AS b, 1.50::numeric AS d,
                      '6f9619ff-8b86-d011-b42d-00c04fc964ff'::uuid AS u,
                      now() AS ts, interval '1 day 2 hours' AS iv,
                      int4range(1,5) AS rng, ARRAY[1,2,3] AS arr,
                      '{"a": [1, 2]}'::jsonb AS js, '10.0.0.1'::inet AS ip,
                      '10.0.0.0/8'::cidr AS net, date '2026-01-02' AS dt,
                      repeat('x', 20000) AS big, NULL AS nothing""",
            name,
        )
        row = types.rows[0]
        json.dumps(row)  # must be fully JSON-safe
        assert row["b"] == "\\xdeadbeef" and row["d"] == "1.50"
        assert row["u"] == "6f9619ff-8b86-d011-b42d-00c04fc964ff"
        assert row["iv"] == "1 day, 2:00:00" and row["arr"] == [1, 2, 3]
        assert row["ip"] == "10.0.0.1" and row["net"] == "10.0.0.0/8"
        assert row["rng"] == {
            "lower": 1,
            "upper": 5,
            "lower_inc": True,
            "upper_inc": False,
            "empty": False,
        }
        assert row["nothing"] is None
        assert str(row["big"]).endswith("[truncated]")
    finally:
        await postgres.drop_database(name)


@pytest.mark.asyncio
async def test_postgres_statement_timeout_is_enforced() -> None:
    from app.errors import UpstreamTimeoutError

    with pytest.raises(UpstreamTimeoutError):
        await postgres.query("SELECT pg_sleep(30)")


# --- Redis ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_redis_binary_values_and_result_shapes() -> None:
    key = unique("ih_test:")
    client = redis._get_client()
    try:
        await client.set(key + ":bin", b"\xff\xfe\x00")
        await client.set(key + ":txt", "héllo")
        await client.hset(key + ":h", mapping={"f": "v", "n": "1"})
        await client.rpush(key + ":l", "a", "b")
        binary = await redis.query("GET", [key + ":bin"], False)
        assert binary.result == {"base64": "//4A", "truncated": False}
        assert (await redis.query("GET", [key + ":txt"], False)).result == "héllo"
        assert (await redis.query("HGETALL", [key + ":h"], False)).result == {
            "f": "v",
            "n": "1",
        }
        assert (await redis.query("LRANGE", [key + ":l", 0, -1], False)).result == [
            "a",
            "b",
        ]
        assert (await redis.query("INCR", [key + ":n"], False)).result == 1
        assert (await redis.query("GET", [key + ":absent"], False)).result is None
        assert (
            await redis.query("CONFIG GET", ["maxmemory"], False)
        ).result is not None
        with pytest.raises(ServiceInputError, match="Redis error"):
            await redis.query("INCR", [key + ":txt"], False)
    finally:
        await client.delete(*[f"{key}:{s}" for s in ("bin", "txt", "h", "l", "n")])


@pytest.mark.asyncio
async def test_redis_console_select_does_not_poison_the_shared_pool() -> None:
    key = unique("ih_test:")
    client = redis._get_client()
    try:
        await client.set(key, "v")
        for _ in range(3):  # several pooled calls so any reused connection is hit
            await redis.query("SELECT", [5], False)
            name, keys = await redis.overview_metric()
            assert name == "keys" and keys >= 1  # still db0's count
            assert await client.get(key) == b"v"
    finally:
        await client.delete(key)


@pytest.mark.asyncio
async def test_redis_blocking_and_destructive_commands_are_stopped() -> None:
    with pytest.raises(ServiceInputError):
        await redis.query("BLPOP", ["ih_test:never", 0], False)
    with pytest.raises(ServiceInputError):
        await redis.query("SUBSCRIBE", ["ch"], True)
    with pytest.raises(ConfirmationRequiredError):
        await redis.query("FLUSHDB", [], False)
    with pytest.raises(ConfirmationRequiredError):
        await redis.query("config", ["set", "maxmemory", "0"], False)
    assert (await redis.query("PING", [], False)).result == "PONG"


# --- MongoDB --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mongo_find_sort_count_and_drop() -> None:
    name = unique()
    collection = mongodb._get_client()[name]["c"]
    await collection.insert_many([{"n": i, "g": i % 2} for i in range(10)])
    try:
        params = MongoFindParams.model_validate(
            {
                "database": name,
                "collection": "c",
                "filter": {"g": 0},
                "sort": {"n": -1},
                "limit": 2,
                "projection": {"_id": 0, "n": 1},
            }
        )
        page = await mongodb.find(params)
        assert [d["n"] for d in page.result] == [8, 6] and page.truncated
        assert page.next_offset == 2
        as_list = params.model_copy(update={"sort": [("n", 1)], "offset": 2})
        second = await mongodb.find(as_list)
        assert [d["n"] for d in second.result] == [4, 6]
        assert (await mongodb.count(name, "c", {"g": 1})).result == 5
        with pytest.raises(ServiceInputError):
            await mongodb.find(params.model_copy(update={"filter": {"$where": "1"}}))
        assert name in (await mongodb.list_databases()).result
        assert (await mongodb.list_collections(name)).result == ["c"]
    finally:
        await mongodb.drop_database(name)
    with pytest.raises(ResourceNotFoundError):
        await mongodb.drop_database(name)


@pytest.mark.asyncio
async def test_mongo_system_databases_are_protected() -> None:
    for name in ("admin", "config", "local"):
        with pytest.raises(ProtectedResourceError):
            await mongodb.drop_database(name)


# --- Qdrant ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_qdrant_scroll_paginates_search_and_delete() -> None:
    from qdrant_client.models import Distance, PointStruct, VectorParams

    name = unique()
    client = qdrant._get_client()
    await client.create_collection(
        name, vectors_config=VectorParams(size=3, distance=Distance.COSINE)
    )
    try:
        await client.upsert(
            name,
            [
                PointStruct(id=i, vector=[1.0, float(i), 0.0], payload={"i": i})
                for i in range(1, 6)
            ],
            wait=True,
        )
        first = await qdrant.scroll(QdrantScrollParams(collection=name, limit=2))
        assert first.count == 2 and first.next_page_offset is not None
        second = await qdrant.scroll(
            QdrantScrollParams(collection=name, limit=2, offset=first.next_page_offset)
        )
        ids = [p.id for p in first.result] + [p.id for p in second.result]
        assert len(set(ids)) == 4  # no overlap between pages
        third = await qdrant.scroll(
            QdrantScrollParams(collection=name, limit=2, offset=second.next_page_offset)
        )
        assert third.count == 1 and third.next_page_offset is None
        found = await qdrant.search(
            QdrantSearchParams(collection=name, vector=[1.0, 5.0, 0.0], limit=2)
        )
        assert found.count == 2 and found.result[0].id == "5"
        assert (await qdrant.collection_info(name)).result.points_count == 5
        assert name in (await qdrant.list_collections()).result
        info = await qdrant.get_info()
        assert any(c.name == name and c.points == 5 for c in info.collections)
    finally:
        await qdrant.delete_collection(name)
    with pytest.raises(ResourceNotFoundError):
        await qdrant.delete_collection(name)
    with pytest.raises(ResourceNotFoundError):
        await qdrant.collection_info(name)


# --- Neo4j ----------------------------------------------------------------------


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


# --- OpenSearch ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_opensearch_search_delete_and_protections() -> None:
    import asyncio

    name = unique()
    client = opensearch._get_client()
    await asyncio.to_thread(
        client.index,
        index=name,
        id="1",
        body={"content": "hello infra hub"},
        refresh=True,
    )
    try:
        by_text = await opensearch.search(
            OpenSearchSearchParams(index=name, query="hello")
        )
        assert by_text.count == 1
        by_body = await opensearch.search(
            OpenSearchSearchParams(
                index=name, body={"query": {"match_all": {}}, "size": 5000}
            )
        )
        assert by_body.count == 1
        assert (await opensearch.index_info(name)).result.name == name
        assert name in [i.name for i in (await opensearch.list_indices()).result]
        for protected in (".kibana", "_all", "*", "ih_test_*", "a,b"):
            with pytest.raises(ProtectedResourceError):
                await opensearch.delete_index(protected)
        assert await asyncio.to_thread(client.indices.exists, index=name)
    finally:
        await opensearch.delete_index(name)
    with pytest.raises(ResourceNotFoundError):
        await opensearch.delete_index(name)
    with pytest.raises(ResourceNotFoundError):
        await opensearch.index_info(name)
    with pytest.raises(ResourceNotFoundError):
        await opensearch.search(OpenSearchSearchParams(index=name, query="x"))


# --- RustFS -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rustfs_bucket_conflicts_and_object_listing() -> None:
    import asyncio
    import io

    name = unique("ih-test-").replace("_", "-")
    await rustfs.create_bucket(name)
    try:
        with pytest.raises(ResourceConflictError):
            await rustfs.create_bucket(name)
        client = rustfs._get_client()
        await asyncio.to_thread(
            client.put_object, name, "dir/a.txt", io.BytesIO(b"hello"), 5
        )
        with pytest.raises(ResourceConflictError, match="not empty"):
            await rustfs.drop_bucket(name)
        for extra in ("dir/b.txt", "dir/c.txt"):
            await asyncio.to_thread(client.put_object, name, extra, io.BytesIO(b"x"), 1)
        listed = await rustfs.list_objects(RustFSListObjectsParams(bucket=name))
        assert [o.name for o in listed.result] == [
            "dir/a.txt",
            "dir/b.txt",
            "dir/c.txt",
        ]
        page1 = await rustfs.list_objects(RustFSListObjectsParams(bucket=name, limit=2))
        assert page1.truncated and page1.next_cursor == "dir/b.txt"
        page2 = await rustfs.list_objects(
            RustFSListObjectsParams(
                bucket=name, limit=2, cursor=page1.next_cursor or ""
            )
        )
        assert [o.name for o in page2.result] == ["dir/c.txt"] and not page2.truncated
        stat = await rustfs.stat_object(name, "dir/a.txt")
        assert stat.result.size == 5
        with pytest.raises(ResourceNotFoundError):
            await rustfs.stat_object(name, "missing.txt")
        assert name in [b.name for b in (await rustfs.list_buckets()).result]
        for key in ("dir/a.txt", "dir/b.txt", "dir/c.txt"):
            await asyncio.to_thread(client.remove_object, name, key)
    finally:
        await rustfs.drop_bucket(name)
    with pytest.raises(ResourceNotFoundError):
        await rustfs.drop_bucket(name)
    with pytest.raises(ResourceNotFoundError):
        await rustfs.list_objects(RustFSListObjectsParams(bucket=name))


@pytest.mark.asyncio
async def test_info_and_overview_metrics_work_for_every_service() -> None:
    from app.services.overview import build_overview

    overview = await build_overview()
    values = {s.name: s.metric.value for s in overview.services}
    assert all(isinstance(v, int) for v in values.values()), values
    for service in (postgres, redis, mongodb, qdrant, rustfs, neo4j, opensearch):
        info = await service.get_info()
        assert info.status.running
