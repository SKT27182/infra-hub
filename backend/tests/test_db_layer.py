"""Unit tests for the database layer (no live PostgreSQL required)."""

import io
import logging
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
from pydantic import SecretStr
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import URL
from sqlalchemy.exc import OperationalError

from alembic import command
from app import cli
from app.auth import user_db
from app.config import Settings, settings
from app.db import provision, session
from app.db import provision as prov
from app.db.base import APP_SCHEMA, Base
from app.db.models import User
from app.db.session import build_engine, dispose_engine, get_engine
from app.infra_docker import DockerClient

NASTY = "p@ss:w/rd%41 #x'\""


def test_url_builders_escape_special_characters(
    make_settings: Any,
) -> None:
    settings: Settings = make_settings(
        INFRA_HUB_DB_APP_PASSWORD=NASTY,
        INFRA_HUB_DB_MIGRATOR_PASSWORD="a@b:c/d%e",
        POSTGRES_PASSWORD="x/y@z",
    )
    for url, password in (
        (settings.app_db_url, NASTY),
        (settings.migrator_db_url, "a@b:c/d%e"),
        (settings.bootstrap_db_url(), "x/y@z"),
    ):
        assert url.drivername == "postgresql+asyncpg"
        assert url.password == password
        assert url.host == "127.0.0.1"
        rendered = url.render_as_string(hide_password=False)
        assert password not in rendered  # percent-encoded by URL.create
    assert settings.app_db_url.database == "infra_hub"
    assert settings.app_db_url.username == "infra_hub_app"
    assert settings.migrator_db_url.username == "infra_hub_migrator"
    assert settings.bootstrap_db_url().database == settings.postgres_db
    assert settings.bootstrap_db_url("other").database == "other"
    assert "***" in repr(settings.app_db_url)


def test_compose_network_urls_use_service_name(make_settings: Any) -> None:
    settings: Settings = make_settings(SERVICE_NETWORK="compose")
    assert settings.app_db_url.host == "postgres"
    assert settings.app_db_url.port == 5432


@pytest.mark.parametrize(
    "field",
    ["INFRA_HUB_DB_NAME", "INFRA_HUB_DB_MIGRATOR_USER", "INFRA_HUB_DB_APP_USER"],
)
@pytest.mark.parametrize(
    "bad", ["Upper", "1abc", 'x"y', "a-b", "", "a" * 64, "x; DROP"]
)
def test_identifier_validation_rejects_bad_names(
    make_settings: Any, field: str, bad: str
) -> None:
    with pytest.raises(PydanticValidationError):
        make_settings(**{field: bad})


def test_quote_ident_validates_and_quotes() -> None:
    assert prov.quote_ident("infra_hub") == '"infra_hub"'
    for bad in ('a"b', "Bad", "x y", ""):
        with pytest.raises(prov.ProvisionError):
            prov.quote_ident(bad)


def test_grant_statements_cover_required_privileges() -> None:
    database_level, schema_level = prov.grant_statements(
        "infra_hub", APP_SCHEMA, "infra_hub_migrator", "infra_hub_app"
    )
    assert database_level == [
        'REVOKE CONNECT ON DATABASE "infra_hub" FROM PUBLIC',
        'GRANT CONNECT ON DATABASE "infra_hub" TO "infra_hub_app"',
    ]
    joined = "\n".join(schema_level)
    assert 'AUTHORIZATION "infra_hub_migrator"' in joined
    assert "REVOKE CREATE ON SCHEMA public FROM PUBLIC" in joined
    assert 'GRANT USAGE ON SCHEMA "infra_hub" TO "infra_hub_app"' in joined
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES" in joined
    assert "GRANT USAGE, SELECT ON SEQUENCES" in joined
    assert "ALL TABLES IN SCHEMA" in joined and "ALL SEQUENCES IN SCHEMA" in joined
    assert "PASSWORD" not in joined


class RecordingConn:
    """Fake AsyncConnection recording statements and bound parameters."""

    def __init__(self, existing_roles: set[str]) -> None:
        self.existing = existing_roles
        self.executed: list[tuple[str, dict[str, Any] | None]] = []
        self.driver_sql: list[str] = []

    async def execute(
        self, statement: Any, params: dict[str, Any] | None = None
    ) -> Any:
        sql = str(statement)
        self.executed.append((sql, params))
        result = MagicMock()
        if "pg_roles" in sql:
            result.first.return_value = (
                (1,) if params and params["name"] in self.existing else None
            )
        if sql.startswith("SELECT format("):
            result.scalar_one.return_value = "CREATE ROLE built-statement"
        return result

    async def exec_driver_sql(self, statement: str) -> None:
        self.driver_sql.append(statement)


@pytest.mark.asyncio
async def test_new_role_password_is_only_a_bound_parameter() -> None:
    conn = RecordingConn(existing_roles=set())
    created = await prov.create_role_if_missing(
        conn, "infra_hub_app", SecretStr(NASTY)  # type: ignore[arg-type]
    )
    assert created is True
    sql_texts = [sql for sql, _ in conn.executed] + conn.driver_sql
    assert all(NASTY not in sql for sql in sql_texts)
    build = next(item for item in conn.executed if item[0].startswith("SELECT format("))
    assert "%L" in build[0] and "%I" in build[0]
    assert build[1] == {"name": "infra_hub_app", "pw": NASTY}
    assert conn.driver_sql == ["CREATE ROLE built-statement"]


@pytest.mark.asyncio
async def test_existing_role_is_never_altered() -> None:
    conn = RecordingConn(existing_roles={"infra_hub_app"})
    created = await prov.create_role_if_missing(
        conn, "infra_hub_app", SecretStr("new-password")  # type: ignore[arg-type]
    )
    assert created is False
    assert conn.driver_sql == []
    assert not any("ALTER" in sql for sql, _ in conn.executed)


def test_connect_error_classification() -> None:
    assert (
        prov.classify_connect_error(asyncpg.InvalidPasswordError("x"))
        is prov.DatabaseAuthError
    )
    wrapped = OperationalError("stmt", {}, asyncpg.InvalidPasswordError("x"))
    assert prov.classify_connect_error(wrapped) is prov.DatabaseAuthError
    assert (
        prov.classify_connect_error(ConnectionRefusedError())
        is prov.DatabaseUnreachableError
    )
    assert prov.classify_connect_error(ValueError("other")) is None


@pytest.mark.asyncio
async def test_seed_admin_does_nothing_when_email_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    existing = User(email="admin@example.com", name="a", password_hash="h")
    monkeypatch.setattr(user_db, "get_by_email", AsyncMock(return_value=existing))
    session = AsyncMock()
    session.add = MagicMock()
    hasher = AsyncMock(return_value="new-hash")

    created = await user_db.seed_initial_admin(session, "Admin@Example.com", hasher)

    assert created is False
    hasher.assert_not_awaited()
    session.add.assert_not_called()
    session.commit.assert_not_awaited()
    assert existing.password_hash == "h"
    assert session.execute.await_count == 1  # advisory lock only


@pytest.mark.asyncio
async def test_seed_admin_inserts_once_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(user_db, "get_by_email", AsyncMock(return_value=None))
    session = AsyncMock()
    session.add = MagicMock()

    created = await user_db.seed_initial_admin(
        session, " Admin@Example.com ", AsyncMock(return_value="hashed")
    )

    assert created is True
    added = session.add.call_args.args[0]
    assert (added.email, added.name, added.password_hash) == (
        "admin@example.com",
        "admin",
        "hashed",
    )
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_repository_maps_database_errors_to_store_unavailable() -> None:
    session = AsyncMock()
    session.scalars.side_effect = OperationalError("stmt", {}, Exception("boom"))
    with pytest.raises(user_db.UserStoreUnavailableError):
        await user_db.get_by_email(session, "a@example.com")
    session.get.side_effect = TimeoutError()
    with pytest.raises(user_db.UserStoreUnavailableError):
        await user_db.get_by_id(session, 1)


def test_public_user_hides_secrets() -> None:
    fields = set(user_db.PublicUser.model_fields)
    assert fields == {
        "id",
        "email",
        "name",
        "is_active",
        "created_at",
        "updated_at",
        "last_login_at",
    }


def test_model_matches_requested_shape() -> None:
    table = Base.metadata.tables["infra_hub.users"]
    assert table.schema == "infra_hub"
    assert {c.name for c in table.columns} == {
        "id",
        "email",
        "name",
        "password_hash",
        "is_active",
        "token_version",
        "created_at",
        "updated_at",
        "last_login_at",
    }
    assert any(i.name == "uq_users_lower_email" and i.unique for i in table.indexes)


@pytest.mark.asyncio
async def test_engine_is_lazy_and_pooled_as_configured() -> None:
    await dispose_engine()
    engine = build_engine()  # building must not connect
    assert engine.pool.size() == 5  # type: ignore[attr-defined]
    await engine.dispose()
    assert get_engine() is get_engine()
    await dispose_engine()


@pytest.mark.asyncio
async def test_lifespan_does_not_migrate_or_seed_and_disposes_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import main

    dispose = AsyncMock()
    monkeypatch.setattr(main, "dispose_engine", dispose)
    monkeypatch.setattr(DockerClient, "initialize", MagicMock())
    monkeypatch.setattr(DockerClient, "close", MagicMock())
    assert not hasattr(main, "user_service")
    async with main.lifespan(main.app):
        dispose.assert_not_awaited()
    dispose.assert_awaited_once()


def test_alembic_offline_sql_for_initial_migration() -> None:
    buffer = io.StringIO()
    config = cli.alembic_config()
    config.output_buffer = buffer
    command.upgrade(config, "head", sql=True)
    sql = buffer.getvalue()
    assert "CREATE TABLE infra_hub.users" in sql
    assert "GENERATED ALWAYS AS IDENTITY" in sql
    assert (
        "CREATE UNIQUE INDEX uq_users_lower_email ON infra_hub.users (lower(email))"
        in sql
    )
    assert "public.alembic_version" in sql


def test_alembic_has_single_head() -> None:
    from alembic.script import ScriptDirectory

    assert ScriptDirectory.from_config(cli.alembic_config()).get_heads() == [
        "0001_users"
    ]


def test_cli_parser_commands() -> None:
    parser = cli.build_parser()
    assert parser.parse_args(["bootstrap", "--timeout", "5"]).timeout == 5.0
    assert parser.parse_args(["wait-db"]).timeout == cli.DEFAULT_WAIT_SECONDS
    with pytest.raises(SystemExit):
        parser.parse_args(["unknown"])


@pytest.mark.asyncio
async def test_bootstrap_runs_steps_in_order_and_stops_on_failure(
    monkeypatch: pytest.MonkeyPatch, make_settings: Any
) -> None:
    calls: list[str] = []

    def step(name: str, fail: bool = False) -> Any:
        async def run(*_: object) -> None:
            calls.append(name)
            if fail:
                raise prov.ProvisionError("boom")

        return run

    monkeypatch.setattr(cli, "run_wait_db", step("wait"))
    monkeypatch.setattr(cli, "run_provision", step("provision"))
    monkeypatch.setattr(cli, "run_migrate", step("migrate", fail=True))
    monkeypatch.setattr(cli, "run_seed_admin", step("seed"))
    with pytest.raises(prov.ProvisionError):
        await cli.run_bootstrap(make_settings(), 1.0)
    assert calls == ["wait", "provision", "migrate"]


SENTINEL = "s3ntinel-p4ssw0rd"  # pragma: allowlist secret


def test_app_engine_hides_parameters() -> None:
    assert session.build_engine().sync_engine.hide_parameters is True


class _BrokenEngine:
    async def dispose(self) -> None:
        return None

    def connect(self) -> Any:
        raise OSError("unreachable")


@pytest.mark.asyncio
async def test_provisioning_engines_hide_parameters_and_log_no_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    kwargs_seen: list[dict[str, Any]] = []

    def fake_engine(*_args: Any, **kwargs: Any) -> _BrokenEngine:
        kwargs_seen.append(kwargs)
        return _BrokenEngine()

    monkeypatch.setattr(provision, "create_async_engine", fake_engine)
    url = URL.create("postgresql+asyncpg", "u", SENTINEL, "127.0.0.1", 5432, "d")
    caplog.set_level(logging.DEBUG)
    with pytest.raises(provision.ProvisionError):
        await provision.verify_login(url, "migrator", 1.0)
    with pytest.raises(provision.ProvisionError):
        await provision.wait_for_database(settings, 0.0, interval=0.0)
    with pytest.raises(OSError):
        await provision.provision(settings)
    assert kwargs_seen and all(k.get("hide_parameters") is True for k in kwargs_seen)
    for record in caplog.records:
        blob = f"{record.getMessage()} {record.args} {record.__dict__}"
        assert SENTINEL not in blob


@pytest.mark.asyncio
async def test_create_role_never_logs_the_password(
    caplog: pytest.LogCaptureFixture,
) -> None:
    conn = MagicMock()
    exists = MagicMock()
    exists.scalar.return_value = None
    built = MagicMock()
    built.scalar_one.return_value = f"CREATE ROLE r PASSWORD '{SENTINEL}'"
    conn.execute = AsyncMock(side_effect=[exists, built])
    conn.exec_driver_sql = AsyncMock()
    caplog.set_level(logging.DEBUG)
    await provision.create_role_if_missing(conn, "r", SecretStr(SENTINEL))
    for record in caplog.records:
        assert SENTINEL not in f"{record.getMessage()} {record.args}"


def test_alembic_env_engine_hides_parameters() -> None:
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "alembic" / "env.py").read_text()
    assert "create_async_engine(settings.migrator_db_url, hide_parameters=True)" in text


def test_reset_hint_names_the_real_command() -> None:
    from pathlib import Path

    text = Path(provision.__file__).read_text()
    assert "make clean-hard" not in text
    assert "make reset CONFIRM=infra-hub" in text
