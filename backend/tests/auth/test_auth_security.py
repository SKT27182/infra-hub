"""Bearer authentication, revocation, throttling and route-boundary tests."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.auth import security as auth
from app.auth import user_db as user_db_module
from app.auth.login_throttle import LoginThrottle, login_throttle
from app.config import Settings, settings
from app.db.models import User
from app.db.session import get_session
from app.main import create_app

PASSWORD = "correct-horse-battery"


PASSWORD_HASH = auth._password_hash.hash(PASSWORD)  # hashed once for the module


NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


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


def login(client: TestClient, password: str = PASSWORD, **extra: Any) -> Any:
    return client.post(
        "/api/v2/auth/login",
        json={"email": "admin@example.test", "password": password, **extra},
    )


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
