"""Bearer authentication, revocation, throttling and route-boundary tests."""

import asyncio
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.db.models import User
from app.db.session import get_session
from app.main import RequestIdMiddleware, RequestSizeLimitMiddleware, create_app
from app.services import auth
from app.services import user_db as user_db_module
from app.services.login_throttle import LoginThrottle, login_throttle

PASSWORD = "correct-horse-battery"
PASSWORD_HASH = auth._password_hash.hash(PASSWORD)  # hashed once for the module
NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
SECRET = settings.jwt_secret.get_secret_value()


class FakeStore:
    """In-memory replacement for the user repository functions."""

    def __init__(self) -> None:
        self.users: dict[int, User] = {}
        self.record_login = AsyncMock(side_effect=self._record_login)

    def add(self, **overrides: Any) -> User:
        values: dict[str, Any] = {
            "id": 7,
            "email": "admin@example.test",
            "name": "Admin",
            "password_hash": PASSWORD_HASH,
            "is_active": True,
            "token_version": 0,
            "created_at": NOW,
            "updated_at": NOW,
            "last_login_at": None,
        }
        user = User(**{**values, **overrides})
        self.users[user.id] = user
        return user

    async def get_by_email(self, _: object, email: str) -> User | None:
        return next(
            (u for u in self.users.values() if u.email == email.strip().lower()), None
        )

    async def get_by_id(self, _: object, user_id: int) -> User | None:
        return self.users.get(user_id)

    async def _record_login(self, _: object, user_id: int) -> User:
        self.users[user_id].last_login_at = NOW
        return self.users[user_id]

    async def revoke_tokens(self, _: object, user_id: int) -> None:
        self.users[user_id].token_version += 1

    async def change_password(self, _: object, user_id: int, new_hash: str) -> User:
        user = self.users[user_id]
        user.password_hash = new_hash
        user.token_version += 1
        return user

    async def update_profile(self, _: object, user_id: int, name: str) -> User:
        self.users[user_id].name = name
        return self.users[user_id]


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    fake = FakeStore()
    for name in (
        "get_by_email",
        "get_by_id",
        "revoke_tokens",
        "change_password",
        "update_profile",
    ):
        monkeypatch.setattr(user_db_module, name, getattr(fake, name))
    monkeypatch.setattr(user_db_module, "record_login", fake.record_login)
    return fake


def build_client(config: Settings = settings) -> TestClient:
    app = create_app(config)
    app.dependency_overrides[get_session] = lambda: AsyncMock()
    return TestClient(app)


@pytest.fixture
def client(store: FakeStore) -> Iterator[TestClient]:
    store.add()
    yield build_client()


def claims_for(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "sub": "7",
        "ver": 0,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": datetime.now(UTC),
        "nbf": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(hours=1),
        "jti": "test-jti",
    }
    return {**base, **overrides}


def token(secret: str = SECRET, algorithm: str = "HS256", **overrides: Any) -> str:
    return jwt.encode(claims_for(**overrides), secret, algorithm=algorithm)


def bearer(value: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {value}"}


def login(client: TestClient, password: str = PASSWORD, **extra: Any) -> Any:
    return client.post(
        "/api/v2/auth/login",
        json={"email": "admin@example.test", "password": password, **extra},
    )


# --- login --------------------------------------------------------------


def test_login_returns_token_user_and_records_login(
    client: TestClient, store: FakeStore
) -> None:
    response = login(client)
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == settings.access_token_minutes * 60
    assert set(body["user"]) == {
        "id",
        "email",
        "name",
        "is_active",
        "created_at",
        "updated_at",
        "last_login_at",
    }
    claims = auth.decode_access_token(body["access_token"])
    assert claims is not None
    assert claims is not None and set(claims) >= set(auth.REQUIRED_CLAIMS)
    assert claims["sub"] == "7" and "email" not in claims
    store.record_login.assert_awaited_once()
    assert (
        client.get("/api/v2/auth/me", headers=bearer(body["access_token"])).json()[
            "email"
        ]
        == "admin@example.test"
    )


def test_unknown_email_and_wrong_password_are_identical_and_verify_dummy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    real = auth.verify_password

    async def spy(password: str, password_hash: str) -> bool:
        seen.append(password_hash)
        return await real(password, password_hash)

    monkeypatch.setattr(auth, "verify_password", spy)
    wrong = login(client, "wrong-password-value")
    unknown = client.post(
        "/api/v2/auth/login",
        json={"email": "nobody@example.test", "password": PASSWORD},
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert wrong.json()["error"]["message"] == "Incorrect email or password"
    assert seen == [PASSWORD_HASH, auth.DUMMY_HASH]


def test_inactive_user_cannot_login_and_dummy_is_verified(
    store: FakeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.add(is_active=False)
    verify = AsyncMock(return_value=False)
    monkeypatch.setattr(auth, "verify_password", verify)
    client = build_client()
    response = login(client)
    assert response.status_code == 401
    verify.assert_awaited_once_with(PASSWORD, auth.DUMMY_HASH)


# --- request authentication ---------------------------------------------


def test_missing_and_malformed_authorization_are_401_with_challenge(
    client: TestClient,
) -> None:
    for headers in ({}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer"}):
        response = client.get("/api/v2/auth/me", headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json()["error"]["message"] == "Authentication required"


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(
            lambda: token(exp=datetime.now(UTC) - timedelta(hours=1)), id="expired"
        ),
        pytest.param(
            lambda: token(nbf=datetime.now(UTC) + timedelta(hours=1)),
            id="not-yet-valid",
        ),
        pytest.param(lambda: token(aud="someone-else"), id="audience"),
        pytest.param(lambda: token(iss="someone-else"), id="issuer"),
        pytest.param(lambda: token(secret="x" * 40), id="other-secret"),
        pytest.param(lambda: token(secret="x" * 64, algorithm="HS512"), id="hs512"),
        pytest.param(lambda: token(SECRET, algorithm="HS512"), id="hs512-right-secret"),
        pytest.param(
            lambda: jwt.encode(claims_for(), None, algorithm="none"), id="alg-none"
        ),
        pytest.param(lambda: token(sub="not-a-number"), id="non-numeric-sub"),
        pytest.param(lambda: token(ver="0"), id="non-int-version"),
    ]
    + [
        pytest.param(
            lambda claim=claim: jwt.encode(
                {k: v for k, v in claims_for().items() if k != claim},
                SECRET,
                algorithm="HS256",
            ),
            id=f"missing-{claim}",
        )
        for claim in auth.REQUIRED_CLAIMS
    ],
)
def test_invalid_tokens_are_rejected(client: TestClient, bad: Any) -> None:
    response = client.get("/api/v2/auth/me", headers=bearer(bad()))
    assert response.status_code == 401


def test_valid_token_for_deleted_or_inactive_user_is_rejected(
    client: TestClient, store: FakeStore
) -> None:
    valid = token()
    assert client.get("/api/v2/auth/me", headers=bearer(valid)).status_code == 200
    store.users[7].is_active = False
    assert client.get("/api/v2/auth/me", headers=bearer(valid)).status_code == 401
    del store.users[7]
    assert client.get("/api/v2/auth/me", headers=bearer(valid)).status_code == 401


def test_store_outage_is_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(*_: object) -> None:
        raise user_db_module.UserStoreUnavailableError("down")

    monkeypatch.setattr(user_db_module, "get_by_id", down)
    assert client.get("/api/v2/auth/me", headers=bearer(token())).status_code == 503


# --- revocation ---------------------------------------------------------


def test_logout_revokes_every_token(client: TestClient, store: FakeStore) -> None:
    first = login(client).json()["access_token"]
    second = login(client).json()["access_token"]
    assert client.post("/api/v2/auth/logout", headers=bearer(first)).status_code == 204
    assert store.users[7].token_version == 1
    for stale in (first, second):
        assert client.get("/api/v2/auth/me", headers=bearer(stale)).status_code == 401


def test_password_change_returns_working_token_and_revokes_others(
    client: TestClient,
) -> None:
    old = login(client).json()["access_token"]
    new_password = "a-brand-new-passphrase"
    response = client.post(
        "/api/v2/auth/me/password",
        headers=bearer(old),
        json={"current_password": PASSWORD, "new_password": new_password},
    )
    assert response.status_code == 200
    fresh = response.json()["access_token"]
    assert client.get("/api/v2/auth/me", headers=bearer(old)).status_code == 401
    assert client.get("/api/v2/auth/me", headers=bearer(fresh)).status_code == 200
    assert login(client, new_password).status_code == 200


def test_password_change_validates_current_and_policy(client: TestClient) -> None:
    headers = bearer(login(client).json()["access_token"])
    wrong = client.post(
        "/api/v2/auth/me/password",
        headers=headers,
        json={"current_password": "nope", "new_password": "long-enough-password"},
    )
    assert wrong.status_code == 400
    short = client.post(
        "/api/v2/auth/me/password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert short.status_code == 422
    too_long = client.post(
        "/api/v2/auth/me/password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "x" * 257},
    )
    assert too_long.status_code == 422


def test_password_change_attempts_are_throttled(
    client: TestClient, store: FakeStore
) -> None:
    headers = bearer(login(client).json()["access_token"])
    payload = {"current_password": "wrong-password-value", "new_password": "x" * 14}
    for _ in range(5):
        wrong = client.post("/api/v2/auth/me/password", headers=headers, json=payload)
        assert wrong.status_code == 400
    blocked = client.post(
        "/api/v2/auth/me/password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "x" * 14},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert store.users[7].token_version == 0  # the correct password was not tried


def test_password_change_success_clears_the_throttle_key(client: TestClient) -> None:
    headers = bearer(login(client).json()["access_token"])
    for _ in range(4):
        client.post(
            "/api/v2/auth/me/password",
            headers=headers,
            json={"current_password": "wrong-password-value", "new_password": "x" * 14},
        )
    ok = client.post(
        "/api/v2/auth/me/password",
        headers=headers,
        json={"current_password": PASSWORD, "new_password": "a-brand-new-passphrase"},
    )
    assert ok.status_code == 200
    assert "pwchange:7" not in login_throttle._failures


def test_profile_update(client: TestClient) -> None:
    headers = bearer(login(client).json()["access_token"])
    response = client.patch(
        "/api/v2/auth/me/profile", headers=headers, json={"name": "  New Name "}
    )
    assert response.json()["name"] == "New Name"


# --- route boundary -----------------------------------------------------

PUBLIC_ROUTES = {
    "/api/v2/health/live",
    "/api/v2/health/ready",
    "/api/v2/auth/login",
}
DOC_ROUTES = {"/api/v2/docs", "/api/v2/openapi.json"}


def test_every_api_route_requires_a_token(client: TestClient) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    http_methods = {"get", "post", "put", "patch", "delete"}
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path in PUBLIC_ROUTES | DOC_ROUTES:
            continue
        assert path.startswith("/api/v2/")
        concrete = re.sub(r"\{[^}]+\}", "x", path)
        for method in http_methods & set(operations):
            response = client.request(method, concrete)
            assert response.status_code == 401, f"{method} {path}"
            checked += 1
    assert checked >= 10
    assert client.get("/api/v2/health/live").status_code == 200


# --- docs and CORS ------------------------------------------------------


def test_docs_only_in_development(make_settings: Any) -> None:
    dev = build_client(make_settings(ENVIRONMENT="development"))
    assert dev.get("/api/v2/docs").status_code == 200
    schema = dev.get("/api/v2/openapi.json").json()
    schemes = schema["components"]["securitySchemes"]
    assert any(s.get("scheme") == "bearer" for s in schemes.values())
    prod = build_client(make_settings(ENVIRONMENT="production"))
    assert prod.get("/api/v2/docs").status_code == 404
    assert prod.get("/api/v2/openapi.json").status_code == 404


def test_cors_headers_only_when_origins_configured(make_settings: Any) -> None:
    preflight = {
        "Origin": "https://ui.example.test",
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    }
    with build_client(make_settings(CORS_ORIGINS="")) as none:
        response = none.options("/api/v2/auth/me", headers=preflight)
        assert "access-control-allow-origin" not in response.headers
    with build_client(make_settings(CORS_ORIGINS="https://ui.example.test")) as some:
        response = some.options("/api/v2/auth/me", headers=preflight)
        assert (
            response.headers["access-control-allow-origin"] == "https://ui.example.test"
        )
        assert "access-control-allow-credentials" not in response.headers
        assert (
            "authorization" in response.headers["access-control-allow-headers"].lower()
        )


# --- throttling ---------------------------------------------------------


def test_login_throttle_blocks_after_five_failures_and_resets(
    client: TestClient,
) -> None:
    for _ in range(5):
        assert login(client, "wrong-password-value").status_code == 401
    blocked = login(client, PASSWORD)
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0
    assert blocked.json()["error"]["code"] == "rate_limited"
    login_throttle.reset()
    for _ in range(4):
        login(client, "wrong-password-value")
    assert login(client).status_code == 200  # success clears the email key
    assert not any(k.startswith("email:") for k in login_throttle._failures)


def test_throttle_checks_do_not_insert_and_store_is_bounded() -> None:
    now = [0.0]
    throttle = LoginThrottle(clock=lambda: now[0], max_keys=100, window=10)
    for i in range(50):
        assert throttle.retry_after(f"ip:{i}", f"email:{i}") == 0
    assert len(throttle) == 0
    for i in range(1000):
        throttle.record_failure(f"ip:{i}")
    assert len(throttle) == 100
    for _ in range(5):
        throttle.record_failure("email:a")
    assert throttle.retry_after("email:a") > 0
    now[0] = 11.0
    assert throttle.retry_after("email:a") == 0
    assert "email:a" not in throttle._failures
    throttle.record_failure("email:b")
    throttle.clear("email:b")
    assert "email:b" not in throttle._failures


# --- hashing ------------------------------------------------------------


@pytest.mark.asyncio
async def test_hashing_runs_in_threads_under_the_semaphore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        auth, "_hash_slots", asyncio.Semaphore(auth.MAX_CONCURRENT_HASHES)
    )
    running = 0
    peak = 0
    threaded: list[object] = []

    async def fake_to_thread(func: Any, *args: Any) -> Any:
        nonlocal running, peak
        threaded.append(func)
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        running -= 1
        return True

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)
    await asyncio.gather(*(auth.verify_password("x", "y") for _ in range(12)))
    assert len(threaded) == 12
    assert 1 < peak <= auth.MAX_CONCURRENT_HASHES


@pytest.mark.asyncio
async def test_hash_and_verify_round_trip_and_policy() -> None:
    hashed = await auth.hash_password("a" * 100)
    assert hashed.startswith("$argon2id$")
    assert await auth.verify_password("a" * 100, hashed)
    assert not await auth.verify_password("b" * 100, hashed)
    assert not await auth.verify_password("x", "not-a-hash")
    auth.validate_new_password("x" * 12)
    auth.validate_new_password("x" * 256)
    for bad in ("x" * 11, "x" * 257):
        with pytest.raises(auth.PasswordPolicyError):
            auth.validate_new_password(bad)


# --- middleware ---------------------------------------------------------


def test_request_body_limit_message_derives_from_setting() -> None:
    test_app = FastAPI()
    test_app.add_middleware(RequestSizeLimitMiddleware)
    test_app.add_middleware(RequestIdMiddleware)

    @test_app.post("/mutation")
    async def mutation(request: Any) -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(test_app)
    oversized = client.post(
        "/mutation",
        content=b"x" * (settings.max_request_body_bytes + 1),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert oversized.status_code == 413
    error = oversized.json()["error"]
    assert error["code"] == "request_too_large"
    assert error["message"] == "Request body exceeds 1 MiB"
    assert error["request_id"] != "unknown"


def test_request_id_is_accepted_when_sane_and_replaced_otherwise(
    client: TestClient,
) -> None:
    ok = client.get("/api/v2/health/live", headers={"X-Request-ID": "abc-123._"})
    assert ok.headers["x-request-id"] == "abc-123._"
    bad = client.get("/api/v2/health/live", headers={"X-Request-ID": "bad id!"})
    assert bad.headers["x-request-id"] != "bad id!"
    assert len(bad.headers["x-request-id"]) == 36
    denied = client.get("/api/v2/auth/me")
    assert denied.json()["error"]["request_id"] == denied.headers["x-request-id"]
