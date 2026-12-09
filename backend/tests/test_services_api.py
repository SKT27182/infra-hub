"""HTTP-layer tests: typed errors, validation, typed queries and OpenAPI."""

from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.auth import security as auth
from app.config import settings
from app.db.models import User
from app.db.session import get_session
from app.errors import (
    ConfirmationRequiredError,
    ProtectedResourceError,
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceInputError,
    UpstreamError,
    UpstreamTimeoutError,
)
from app.main import create_app
from app.services.mongodb.schemas import MongoCountResult
from app.services.postgres.schemas import PostgresQueryResponse
from app.services.redis.schemas import RedisQueryResponse
from app.services.registry import mongodb, opensearch, postgres, qdrant, redis, rustfs


def _user() -> User:
    return User(
        id=7,
        email="admin@example.com",
        name="A",
        password_hash="h",
        is_active=True,
        token_version=0,
    )


@pytest.fixture
def client() -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_session] = lambda: AsyncMock()
    app.dependency_overrides[auth.get_current_user] = _user
    return TestClient(app)


ERRORS = [
    (ServiceInputError("bad"), 422, "invalid_input"),
    (ResourceNotFoundError("nope"), 404, "not_found"),
    (ResourceConflictError("exists"), 409, "conflict"),
    (ProtectedResourceError("protected"), 403, "protected_resource"),
    (ConfirmationRequiredError("confirm"), 409, "confirmation_required"),
    (UpstreamTimeoutError("slow"), 504, "operation_timeout"),
    (UpstreamError("down"), 502, "upstream_failure"),
]

RESOURCE_ROUTES = [
    ("post", "/api/v2/services/postgres/databases/ih_db", postgres, "create_database"),
    ("delete", "/api/v2/services/postgres/databases/ih_db", postgres, "drop_database"),
    ("post", "/api/v2/services/rustfs/buckets/ih-bucket", rustfs, "create_bucket"),
    ("delete", "/api/v2/services/rustfs/buckets/ih-bucket", rustfs, "drop_bucket"),
    ("delete", "/api/v2/services/mongodb/databases/ih_db", mongodb, "drop_database"),
    ("delete", "/api/v2/services/qdrant/collections/ih_c", qdrant, "delete_collection"),
    ("delete", "/api/v2/services/opensearch/indices/ih_i", opensearch, "delete_index"),
]


@pytest.mark.parametrize(("method", "path", "service", "attr"), RESOURCE_ROUTES)
@pytest.mark.parametrize(("error", "status", "code"), ERRORS)
def test_adapter_errors_map_to_the_v2_envelope(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
    service: Any,
    attr: str,
    error: Exception,
    status: int,
    code: str,
) -> None:
    monkeypatch.setattr(service, attr, AsyncMock(side_effect=error))
    response = client.request(method, path)
    assert response.status_code == status
    body = response.json()["error"]
    assert body["code"] == code
    assert body["message"] == str(error)
    assert body["request_id"]


@pytest.mark.parametrize(("method", "path", "service", "attr"), RESOURCE_ROUTES)
def test_success_is_201_with_name_or_204(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
    service: Any,
    attr: str,
) -> None:
    mock = AsyncMock(return_value=None)
    monkeypatch.setattr(service, attr, mock)
    response = client.request(method, path)
    if method == "post":
        assert response.status_code == 201
        assert response.json() == {"name": path.rsplit("/", 1)[1]}
    else:
        assert response.status_code == 204 and response.content == b""
    mock.assert_awaited_once()


@pytest.mark.parametrize(
    ("method", "path", "service", "attr"),
    [
        (
            "post",
            "/api/v2/services/postgres/databases/1bad",
            postgres,
            "create_database",
        ),
        (
            "post",
            "/api/v2/services/postgres/databases/a;drop",
            postgres,
            "create_database",
        ),
        (
            "delete",
            "/api/v2/services/postgres/databases/%22x",
            postgres,
            "drop_database",
        ),
        ("post", "/api/v2/services/rustfs/buckets/Upper", rustfs, "create_bucket"),
        ("post", "/api/v2/services/rustfs/buckets/ab", rustfs, "create_bucket"),
        ("post", "/api/v2/services/rustfs/buckets/a..b", rustfs, "create_bucket"),
        (
            "post",
            "/api/v2/services/rustfs/buckets/192.168.0.1",
            rustfs,
            "create_bucket",
        ),
        ("delete", "/api/v2/services/mongodb/databases/a$b", mongodb, "drop_database"),
        (
            "delete",
            "/api/v2/services/qdrant/collections/a%20b",
            qdrant,
            "delete_collection",
        ),
        ("post", "/api/v2/containers/-bad/start", None, ""),
    ],
)
def test_invalid_names_are_422_before_any_driver_call(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
    service: Any,
    attr: str,
) -> None:
    mock = AsyncMock()
    if service is not None:
        monkeypatch.setattr(service, attr, mock)
    response = client.request(method, path)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    mock.assert_not_awaited()


def test_unknown_service_is_404(client: TestClient) -> None:
    assert client.get("/api/v2/services/nope/info").status_code == 404
    assert client.post("/api/v2/services/nope/start").status_code == 404


# --- typed query requests ------------------------------------------------------

BAD_QUERIES = [
    ("mongodb", {"action": "nope", "params": {}}),
    ("mongodb", {"action": "find", "params": {"database": "d"}}),
    (
        "mongodb",
        {
            "action": "find",
            "params": {"database": "d", "collection": "c", "limit": "abc"},
        },
    ),
    (
        "mongodb",
        {
            "action": "find",
            "params": {"database": "d", "collection": "c", "limit": 100000},
        },
    ),
    (
        "mongodb",
        {
            "action": "find",
            "params": {"database": "d", "collection": "c", "sort": {"a": 2}},
        },
    ),
    (
        "mongodb",
        {
            "action": "find",
            "params": {"database": "d", "collection": "c", "filter": []},
        },
    ),
    ("rustfs", {"action": "list_objects", "params": {"bucket": "Bad_Name"}}),
    ("rustfs", {"action": "list_objects", "params": {"bucket": "good", "limit": 0}}),
    ("qdrant", {"action": "search", "params": {"collection": "c", "vector": []}}),
    ("qdrant", {"action": "search", "params": {"collection": "c", "vector": [1, "x"]}}),
    ("qdrant", {"action": "search", "params": {"collection": "c", "vector": [True]}}),
    ("qdrant", {"action": "scroll", "params": {"collection": "c", "limit": 1000}}),
    ("neo4j", {"action": "run_cypher", "params": {"cypher": ""}}),
    (
        "neo4j",
        {"action": "run_cypher", "params": {"cypher": "RETURN 1", "limit": 10_000}},
    ),
    ("opensearch", {"action": "search", "params": {"index": "i"}}),
    (
        "opensearch",
        {"action": "search", "params": {"index": "i", "query": "a", "body": {}}},
    ),
    ("opensearch", {"action": "search", "params": {"index": "UPPER", "query": "a"}}),
    (
        "opensearch",
        {"action": "knn_search", "params": {"index": "i", "vector": [1], "k": 1000}},
    ),
    ("redis", {"command": "", "args": []}),
    ("redis", {"command": "GET", "args": [[1]]}),
    ("redis", {"command": "SET", "args": ["x" * 70_000]}),
    ("redis", {"command": "SET", "args": ["a"] * 1001}),
    ("postgres", {"query": "", "database": None}),
    ("postgres", {"query": "SELECT 1", "database": "bad;name"}),
]


@pytest.mark.parametrize(("service", "payload"), BAD_QUERIES)
def test_bad_query_payloads_are_422_not_502(
    client: TestClient, service: str, payload: dict[str, Any]
) -> None:
    response = client.post(f"/api/v2/services/{service}/query", json=payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


def test_query_requests_reject_unknown_fields(client: TestClient) -> None:
    response = client.post(
        "/api/v2/services/mongodb/query",
        json={"action": "list_databases", "params": {}, "extra": 1},
    )
    assert response.status_code == 422


def test_valid_typed_query_reaches_the_adapter(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    mock = AsyncMock(return_value=MongoCountResult(result=3))
    monkeypatch.setattr(mongodb, "count", mock)
    response = client.post(
        "/api/v2/services/mongodb/query",
        json={"action": "count", "params": {"database": "d", "collection": "c"}},
    )
    assert response.status_code == 200
    assert response.json() == {"action": "count", "result": 3}
    mock.assert_awaited_once_with("d", "c", {})


def test_postgres_and_redis_responses_are_typed(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        postgres,
        "query",
        AsyncMock(
            return_value=PostgresQueryResponse(
                database="postgres",
                command=None,
                row_count=1,
                truncated=False,
                columns=["a"],
                rows=[{"a": 1}],
            )
        ),
    )
    assert client.post(
        "/api/v2/services/postgres/query", json={"query": "select 1 as a"}
    ).json()["rows"] == [{"a": 1}]
    monkeypatch.setattr(
        redis, "query", AsyncMock(return_value=RedisQueryResponse(result="PONG"))
    )
    assert client.post(
        "/api/v2/services/redis/query", json={"command": "PING"}
    ).json() == {"result": "PONG"}


def test_destructive_redis_command_without_confirm_is_409(client: TestClient) -> None:
    response = client.post(
        "/api/v2/services/redis/query", json={"command": "flushall", "args": []}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "confirmation_required"


def test_blocking_redis_command_is_422(client: TestClient) -> None:
    response = client.post(
        "/api/v2/services/redis/query", json={"command": "BLPOP", "args": ["k", 0]}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"


def test_mongo_javascript_operators_are_422(client: TestClient) -> None:
    filt: dict[str, Any]
    for filt in (
        {"$where": "1==1"},
        {"a": {"$function": {"body": "x"}}},
        {"$and": [{"$expr": {"$accumulator": {}}}]},
    ):
        response = client.post(
            "/api/v2/services/mongodb/query",
            json={
                "action": "find",
                "params": {"database": "d", "collection": "c", "filter": filt},
            },
        )
        assert response.status_code == 422, filt
        assert response.json()["error"]["code"] == "invalid_input"


# --- overview and OpenAPI ------------------------------------------------------


def test_openapi_describes_responses_precisely(client: TestClient) -> None:
    schema = client.app.openapi()  # type: ignore[attr-defined]
    paths = schema["paths"]
    must_be_typed = [
        ("/api/v2/services", "get"),
        ("/api/v2/services/overview", "get"),
        ("/api/v2/services/{name}/info", "get"),
        ("/api/v2/services/{name}/start", "post"),
        ("/api/v2/services/postgres/query", "post"),
        ("/api/v2/services/redis/query", "post"),
        ("/api/v2/services/mongodb/query", "post"),
        ("/api/v2/services/rustfs/query", "post"),
        ("/api/v2/services/qdrant/query", "post"),
        ("/api/v2/services/neo4j/query", "post"),
        ("/api/v2/services/opensearch/query", "post"),
        ("/api/v2/containers", "get"),
        ("/api/v2/containers/health", "get"),
    ]
    for path, method in must_be_typed:
        content = paths[path][method]["responses"]["200"]["content"]["application/json"]
        schema_node = content["schema"]
        assert schema_node != {"type": "object", "additionalProperties": True}, path
        assert (
            "$ref" in schema_node
            or "oneOf" in schema_node
            or schema_node.get("items", {}).get("$ref")
        ), (path, schema_node)
    created = paths["/api/v2/services/postgres/databases/{db_name}"]["post"][
        "responses"
    ]
    assert "201" in created
    deleted = paths["/api/v2/services/postgres/databases/{db_name}"]["delete"][
        "responses"
    ]
    assert "204" in deleted
    for service in ("mongodb", "rustfs", "qdrant", "neo4j", "opensearch"):
        body = paths[f"/api/v2/services/{service}/query"]["post"]["requestBody"]
        request_schema = body["content"]["application/json"]["schema"]
        assert request_schema.get("discriminator", {}).get("propertyName") == "action"


def test_overview_endpoint_returns_typed_services(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.schemas import (
        OverviewMetric,
        ServiceOverview,
        ServicesOverviewResponse,
        ServiceStatus,
    )
    from app.services import overview

    value = ServicesOverviewResponse(
        services=[
            ServiceOverview(
                name="redis",
                display_name="Redis",
                status=ServiceStatus(
                    name="redis", display_name="Redis", running=True, healthy=True
                ),
                metric=OverviewMetric(label="keys", value=None),
                version="8.8.6",
                connection_url="redis://127.0.0.1:63791",
            )
        ]
    )
    monkeypatch.setattr(overview, "build_overview", AsyncMock(return_value=value))
    overview.overview_cache.clear()
    body = client.get("/api/v2/services/overview").json()
    assert body["services"][0]["metric"] == {"label": "keys", "value": None}
