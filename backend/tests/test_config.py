"""Settings validation and service addressing."""

from collections.abc import Callable

import pytest
from pydantic import ValidationError

from app.config import CONTAINER_PORTS, MissingSettingError, Settings

MakeSettings = Callable[..., Settings]


def test_missing_required_secret_fails_without_leaking_values(
    make_settings: MakeSettings,
    monkeypatch: pytest.MonkeyPatch,
    test_env: dict[str, str],
) -> None:
    make_settings()
    monkeypatch.delenv("REDIS_PASSWORD")
    with pytest.raises(ValidationError) as caught:
        Settings(_env_file=None)  # type: ignore[call-arg]
    message = str(caught.value)
    assert "redis_password" in message.lower()
    assert not any(value in message for value in test_env.values() if len(value) > 12)


def test_blank_secret_is_rejected(make_settings: MakeSettings) -> None:
    with pytest.raises(ValidationError):
        make_settings(RUSTFS_SECRET_KEY="")


def test_invalid_value_error_does_not_echo_input(make_settings: MakeSettings) -> None:
    with pytest.raises(ValidationError) as caught:
        make_settings(POSTGRES_PORT="not-a-port-secret-marker")
    assert "secret-marker" not in str(caught.value)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "not-an-ip"])
def test_non_loopback_service_bind_host_is_rejected(
    make_settings: MakeSettings, host: str
) -> None:
    with pytest.raises(ValidationError, match="SERVICE_BIND_HOST"):
        make_settings(SERVICE_BIND_HOST=host)


def test_api_host_may_bind_all_interfaces(make_settings: MakeSettings) -> None:
    assert make_settings(API_HOST="0.0.0.0").api_host == "0.0.0.0"


def test_short_jwt_secret_is_rejected(make_settings: MakeSettings) -> None:
    with pytest.raises(ValidationError, match="32 bytes") as caught:
        make_settings(JWT_SECRET="too-short")
    assert "too-short" not in str(caught.value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("LOG_LEVEL", "LOUD"),
        ("DB_POOL_SIZE", "0"),
        ("DB_MAX_OVERFLOW", "51"),
        ("SERVICE_REQUEST_TIMEOUT_SECONDS", "0"),
        ("SERVICE_REQUEST_TIMEOUT_SECONDS", "121"),
        ("API_PORT", "70000"),
        ("ENVIRONMENT", "staging"),
        ("SERVICE_NETWORK", "bridge"),
    ],
)
def test_out_of_range_values_are_rejected(
    make_settings: MakeSettings, name: str, value: str
) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{name: value})


def test_log_level_is_normalized_and_cors_is_parsed(
    make_settings: MakeSettings,
) -> None:
    configured = make_settings(
        LOG_LEVEL="debug", CORS_ORIGINS="http://a.test, http://b.test,"
    )
    assert configured.log_level == "DEBUG"
    assert configured.cors_origins == ["http://a.test", "http://b.test"]
    assert make_settings(CORS_ORIGINS="").cors_origins == []


def test_host_network_uses_ipv4_loopback_and_published_ports(
    make_settings: MakeSettings,
) -> None:
    configured = make_settings(SERVICE_NETWORK="host")
    assert configured.postgres_endpoint.host == "127.0.0.1"
    assert configured.postgres_endpoint.port == 54321
    assert configured.redis_endpoint.address == "127.0.0.1:63791"
    assert configured.mongodb_endpoint.address == "127.0.0.1:27018"
    assert configured.qdrant_endpoint.address == "127.0.0.1:6333"
    assert configured.rustfs_endpoint.address == "127.0.0.1:9000"
    assert configured.neo4j_endpoint.address == "127.0.0.1:7687"
    assert configured.opensearch_endpoint.address == "127.0.0.1:9200"
    assert "@127.0.0.1:54321/" in configured.postgres_url


def test_compose_network_uses_service_names_and_container_ports(
    make_settings: MakeSettings,
) -> None:
    configured = make_settings(
        SERVICE_NETWORK="compose", POSTGRES_PORT="1111", REDIS_PORT="2222"
    )
    assert configured.postgres_endpoint.address == "postgres:5432"
    assert configured.redis_endpoint.address == "redis:6379"
    assert configured.mongodb_endpoint.address == "mongodb:27017"
    assert configured.qdrant_endpoint.address == "qdrant:6333"
    assert configured.rustfs_endpoint.address == "rustfs:9000"
    assert configured.neo4j_endpoint.address == "neo4j:7687"
    assert configured.opensearch_endpoint.address == "opensearch:9200"
    assert set(CONTAINER_PORTS) == {
        "postgres",
        "redis",
        "mongodb",
        "qdrant",
        "rustfs",
        "neo4j",
        "opensearch",
    }
    assert "localhost" not in configured.postgres_url
    assert "@postgres:5432/" in configured.postgres_url


def test_user_facing_urls_use_public_host_and_published_ports(
    make_settings: MakeSettings,
) -> None:
    configured = make_settings(
        SERVICE_NETWORK="compose", SERVICE_PUBLIC_HOST="203.0.113.7"
    )
    assert configured.postgres_admin_url == "http://203.0.113.7:5050"
    assert configured.neo4j_bolt_uri == "bolt://203.0.113.7:7687"
    assert configured.opensearch_url == "http://203.0.113.7:9200"
    assert configured.qdrant_admin_url == "http://203.0.113.7:6333/dashboard"


def test_api_runtime_does_not_need_migrator_or_initial_admin_secrets(
    make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_settings()
    monkeypatch.delenv("INFRA_HUB_DB_MIGRATOR_PASSWORD")
    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD")
    configured = Settings(_env_file=None)  # type: ignore[call-arg]
    assert configured.infra_hub_db_migrator_password is None
    assert configured.initial_admin_password is None
    assert configured.app_db_url.password  # the app role still works


def test_commands_that_need_the_missing_secrets_fail_without_values(
    make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_settings()
    monkeypatch.delenv("INFRA_HUB_DB_MIGRATOR_PASSWORD")
    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD")
    configured = Settings(_env_file=None)  # type: ignore[call-arg]
    with pytest.raises(MissingSettingError, match="INFRA_HUB_DB_MIGRATOR_PASSWORD"):
        configured.migrator_db_url  # noqa: B018
    with pytest.raises(MissingSettingError, match="INITIAL_ADMIN_PASSWORD"):
        configured.initial_admin_secret  # noqa: B018


def test_blank_optional_secret_is_rejected(make_settings: MakeSettings) -> None:
    with pytest.raises(ValidationError):
        make_settings(INITIAL_ADMIN_PASSWORD="")


@pytest.mark.parametrize("command", ["seed-admin", "provision", "migrate"])
def test_cli_reports_missing_secret_and_exits_nonzero(
    command: str, make_settings: MakeSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import cli

    make_settings()
    monkeypatch.delenv("INFRA_HUB_DB_MIGRATOR_PASSWORD")
    monkeypatch.delenv("INITIAL_ADMIN_PASSWORD")
    configured = Settings(_env_file=None)  # type: ignore[call-arg]
    monkeypatch.setattr(cli, "get_settings", lambda: configured)
    monkeypatch.setattr(cli, "configure_logging", lambda level: None)
    assert cli.main([command]) == 1


def test_rustfs_console_url_includes_the_console_path(
    make_settings: MakeSettings,
) -> None:
    configured = make_settings(
        SERVICE_PUBLIC_HOST="203.0.113.7", RUSTFS_CONSOLE_PORT="9101"
    )
    assert configured.rustfs_admin_url == "http://203.0.113.7:9101/rustfs/console/"
    assert (
        make_settings(SERVICE_NETWORK="compose").rustfs_endpoint.address
        == "rustfs:9000"
    )
