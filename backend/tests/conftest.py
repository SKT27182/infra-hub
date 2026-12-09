"""Secure deterministic environment defaults for the backend test suite."""

import os
from collections.abc import Callable
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from app.config import Settings

# Synthetic values only. Real environment variables take precedence over a
# local root .env, which keeps the suite hermetic (CI has no .env at all).
TEST_ENV: dict[str, str] = {
    "ENVIRONMENT": "development",
    "LOG_LEVEL": "INFO",
    "API_HOST": "127.0.0.1",
    "API_PORT": "8888",
    "WEB_HOST": "127.0.0.1",
    "WEB_PORT": "5143",
    "CORS_ORIGINS": "",
    "SERVICE_PUBLIC_HOST": "127.0.0.1",
    "SERVICE_BIND_HOST": "127.0.0.1",
    "SERVICE_NETWORK": "host",
    "SERVICE_REQUEST_TIMEOUT_SECONDS": "10",
    "JWT_SECRET": "test-signing-secret-with-at-least-32-bytes",
    "INITIAL_ADMIN_EMAIL": "admin@example.com",
    "INITIAL_ADMIN_PASSWORD": "test-admin-password-with-adequate-length",
    "INFRA_HUB_DB_MIGRATOR_PASSWORD": "test-migrator-password",
    "INFRA_HUB_DB_APP_PASSWORD": "test-app-password",
    "POSTGRES_USER": "test_admin",
    "POSTGRES_PASSWORD": "test-postgres-password",
    "POSTGRES_PORT": "54321",
    "PGADMIN_PASSWORD": "test-pgadmin-password",
    "REDIS_PASSWORD": "test-redis-password",
    "REDIS_PORT": "63791",
    "MONGO_USER": "test_admin",
    "MONGO_PASSWORD": "test-mongodb-password",
    "MONGO_PORT": "27018",
    "QDRANT_API_KEY": "test-qdrant-api-key",
    "QDRANT_HTTP_PORT": "6333",
    "RUSTFS_ACCESS_KEY": "test_admin",
    "RUSTFS_SECRET_KEY": "test-rustfs-password",
    "RUSTFS_API_PORT": "9000",
    "NEO4J_USER": "neo4j",
    "NEO4J_PASSWORD": "test-neo4j-password",
    "NEO4J_BOLT_PORT": "7687",
    "OPENSEARCH_PORT": "9200",
}
# Integration runs (INFRA_HUB_INTEGRATION=1) use the real root .env / environment
# against a live PostgreSQL instead of the synthetic values.
if os.environ.get("INFRA_HUB_INTEGRATION") != "1":
    os.environ.update(TEST_ENV)


@pytest.fixture
def test_env() -> dict[str, str]:
    """Synthetic baseline environment used by the suite."""
    return dict(TEST_ENV)


@pytest.fixture
def make_settings(
    monkeypatch: pytest.MonkeyPatch, test_env: dict[str, str]
) -> Callable[..., Settings]:
    """Build Settings from the baseline plus overrides, ignoring any .env file."""

    def build(**overrides: str) -> Settings:
        from app.config import Settings

        for key, value in {**test_env, **overrides}.items():
            monkeypatch.setenv(key, value)
        return Settings(_env_file=None)  # type: ignore[call-arg]

    return build


@pytest.fixture(autouse=True)
def reset_login_throttle() -> None:
    """Keep the process-wide login throttle isolated between tests."""
    from app.services.login_throttle import login_throttle

    login_throttle.reset()
