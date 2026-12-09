"""Account CLI commands and repository safeguards (no live database)."""

import io
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app import cli
from app.auth import security as auth
from app.auth import user_db
from app.db.models import User


def make_user(email: str, user_id: int, active: bool = True) -> User:
    return User(
        id=user_id,
        email=email,
        name=email.split("@")[0],
        password_hash="h",
        is_active=active,
        token_version=0,
    )


class FakeScalars:
    def __init__(self, rows: list[User]) -> None:
        self._rows = rows

    def all(self) -> list[User]:
        return self._rows


def fake_session(active: list[User]) -> MagicMock:
    session = MagicMock()
    session.scalars = AsyncMock(return_value=FakeScalars(active))
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    return session


@pytest.mark.asyncio
async def test_disable_refuses_the_last_active_user() -> None:
    only = make_user("a@example.com", 1)
    session = fake_session([only])
    with pytest.raises(user_db.LastActiveUserError):
        await user_db.disable_user(session, "A@example.com")
    assert only.is_active and only.token_version == 0
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_disable_bumps_token_version_when_another_user_is_active() -> None:
    one, two = make_user("a@example.com", 1), make_user("b@example.com", 2)
    session = fake_session([one, two])
    result = await user_db.disable_user(session, "b@example.com")
    assert result is two
    assert not two.is_active and two.token_version == 1
    assert one.is_active and one.token_version == 0
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_disable_locks_active_rows_for_update() -> None:
    session = fake_session(
        [make_user("a@example.com", 1), make_user("b@example.com", 2)]
    )
    await user_db.disable_user(session, "a@example.com")
    statement = session.scalars.await_args.args[0]
    assert "FOR UPDATE" in str(statement)
    assert "ORDER BY" in str(statement)


@pytest.mark.asyncio
async def test_disable_unknown_and_already_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = fake_session(
        [make_user("a@example.com", 1), make_user("c@example.com", 3)]
    )
    monkeypatch.setattr(user_db, "get_by_email", AsyncMock(return_value=None))
    with pytest.raises(user_db.UserNotFoundError):
        await user_db.disable_user(session, "ghost@example.com")
    gone = make_user("b@example.com", 2, active=False)
    monkeypatch.setattr(user_db, "get_by_email", AsyncMock(return_value=gone))
    assert await user_db.disable_user(session, "b@example.com") is gone
    assert gone.token_version == 0


@pytest.mark.asyncio
async def test_create_user_rejects_duplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        user_db, "get_by_email", AsyncMock(return_value=make_user("a@example.com", 1))
    )
    session = MagicMock()
    session.add = MagicMock()
    with pytest.raises(user_db.UserExistsError):
        await user_db.create_user(session, "A@Example.com", "A", "hash")
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_create_user_normalizes_email(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(user_db, "get_by_email", AsyncMock(return_value=None))
    session = MagicMock()
    session.add = MagicMock()
    session.commit = AsyncMock()
    user = await user_db.create_user(session, " New@Example.com ", " Name ", "hash")
    assert (user.email, user.name, user.password_hash) == (
        "new@example.com",
        "Name",
        "hash",
    )


def run_cli(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], stdin: str = ""
) -> tuple[int, AsyncMock]:
    dispatch = AsyncMock()
    monkeypatch.setattr(cli, "dispatch", dispatch)
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    return cli.main(argv), dispatch


def test_create_user_rejects_weak_passwords_before_touching_the_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, dispatch = run_cli(
        monkeypatch,
        ["create-user", "--email", "a@example.com", "--name", "A", "--password-stdin"],
        "short\n",
    )
    assert code == 1
    dispatch.assert_not_called()


def test_create_user_accepts_a_policy_compliant_stdin_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, dispatch = run_cli(
        monkeypatch,
        ["create-user", "--email", "a@example.com", "--name", "A", "--password-stdin"],
        "a-long-enough-password\n",
    )
    assert code == 0
    assert dispatch.await_args is not None
    assert dispatch.await_args.args[-1] == "a-long-enough-password"


def test_prompted_passwords_must_match(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = iter(["a-long-enough-password", "different-password-here"])
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(answers))
    with pytest.raises(auth.PasswordPolicyError):
        cli.read_password(from_stdin=False)


@pytest.mark.parametrize(
    "error",
    [user_db.UserExistsError("x"), user_db.LastActiveUserError("x")],
)
def test_domain_errors_exit_nonzero(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    async def failing(*_: Any, **__: Any) -> None:
        raise error

    monkeypatch.setattr(cli, "dispatch", failing)
    assert cli.main(["disable", "--email", "a@example.com"]) == 1


def test_account_commands_are_registered() -> None:
    parser = cli.build_parser()
    assert parser.parse_args(["list-users"]).command == "list-users"
    assert parser.parse_args(["enable", "--email", "a@b.co"]).email == "a@b.co"
    with pytest.raises(SystemExit):
        parser.parse_args(["disable"])
