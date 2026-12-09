"""Operational commands: ``python -m app.cli <command>``.

Provisioning: ``wait-db``, ``provision``, ``migrate``, ``seed-admin``,
``bootstrap`` (all of the above, in order, stopping at the first failure).

Accounts (application role; passwords are read from a prompt or stdin and are
never echoed or logged): ``create-user``, ``set-password``, ``disable``,
``enable``, ``list-users``.

Contract: ``openapi`` prints the API schema as JSON (no server or database needed).
"""

import argparse
import asyncio
import getpass
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from alembic.config import Config
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import DBAPIError

from alembic import command
from app.auth import security as auth
from app.auth import user_db
from app.config import MissingSettingError, Settings, get_settings
from app.db import provision as provisioning
from app.db.session import dispose_engine, get_sessionmaker
from app.logging_config import configure_logging

logger = logging.getLogger("infra_hub.cli")

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_WAIT_SECONDS = 90.0


def alembic_config() -> Config:
    """Alembic configuration; the database URL comes from ``env.py``.

    ``alembic.ini`` is looked up in the working directory first (container
    images install the package into site-packages and ship it next to the
    entrypoint), then next to the source tree.
    """
    for directory in (Path.cwd(), BACKEND_DIR):
        candidate = directory / "alembic.ini"
        if candidate.is_file():
            return Config(str(candidate))
    raise FileNotFoundError("alembic.ini not found")


async def run_wait_db(settings: Settings, timeout: float) -> None:
    """Wait for PostgreSQL to accept superuser connections."""
    await provisioning.wait_for_database(settings, timeout)


async def run_provision(settings: Settings) -> None:
    """Create roles, database, schema and grants."""
    await provisioning.provision(settings)


async def run_migrate() -> None:
    """Apply Alembic migrations as the migrator role (runs in a worker thread)."""
    await asyncio.to_thread(command.upgrade, alembic_config(), "head")
    logger.info("Migrations are up to date")


async def run_seed_admin(settings: Settings) -> bool:
    """Seed the initial admin once, as the application role."""
    password = auth.validate_new_password(
        settings.initial_admin_secret.get_secret_value()
    )
    async with get_sessionmaker()() as session:
        created = await user_db.seed_initial_admin(
            session,
            str(settings.initial_admin_email),
            lambda: auth.hash_password(password),
        )
    logger.info(
        "Initial admin %s", "created" if created else "already exists; left unchanged"
    )
    return created


async def run_create_user(email: str, name: str, password: str) -> None:
    """Create an active user (fails if the email exists)."""
    password_hash = await auth.hash_password(auth.validate_new_password(password))
    async with get_sessionmaker()() as session:
        await user_db.create_user(session, email, name, password_hash)
    logger.info("Created user %s", email.strip().lower())


async def run_set_password(email: str, password: str) -> None:
    """Set a new password and revoke the user's existing tokens."""
    password_hash = await auth.hash_password(auth.validate_new_password(password))
    async with get_sessionmaker()() as session:
        user = await user_db.get_by_email(session, email)
        if user is None:
            raise user_db.UserNotFoundError("No user with this email")
        await user_db.change_password(session, user.id, password_hash)
    logger.info("Password updated for %s; existing tokens revoked", email)


async def run_disable(email: str) -> None:
    """Disable a user (never the last active one) and revoke their tokens."""
    async with get_sessionmaker()() as session:
        await user_db.disable_user(session, email)
    logger.info("Disabled %s", email.strip().lower())


async def run_enable(email: str) -> None:
    """Re-enable a user."""
    async with get_sessionmaker()() as session:
        await user_db.enable_user(session, email)
    logger.info("Enabled %s", email.strip().lower())


async def run_list_users() -> None:
    """Log every account (no password hashes)."""
    async with get_sessionmaker()() as session:
        users = await user_db.list_users(session)
    for user in users:
        logger.info(
            "%s | %s | %s | last login: %s",
            user.email,
            user.name,
            "active" if user.is_active else "disabled",
            user.last_login_at.isoformat() if user.last_login_at else "never",
        )
    logger.info("%d user(s)", len(users))


def read_password(from_stdin: bool) -> str:
    """Read a password from stdin (one line) or an interactive double prompt."""
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != first:
        raise auth.PasswordPolicyError("Passwords do not match")
    return first


async def run_bootstrap(settings: Settings, timeout: float) -> None:
    """wait-db, provision, migrate, seed-admin; stop at the first failure."""
    await run_wait_db(settings, timeout)
    await run_provision(settings)
    await run_migrate()
    await run_seed_admin(settings)


async def dispatch(
    command_name: str,
    settings: Settings,
    timeout: float,
    args: argparse.Namespace | None = None,
    password: str = "",
) -> None:
    """Run one CLI command and release pooled connections."""
    try:
        if args is not None and command_name == "create-user":
            await run_create_user(args.email, args.name, password)
        elif args is not None and command_name == "set-password":
            await run_set_password(args.email, password)
        elif args is not None and command_name == "disable":
            await run_disable(args.email)
        elif args is not None and command_name == "enable":
            await run_enable(args.email)
        elif command_name == "list-users":
            await run_list_users()
        elif command_name == "wait-db":
            await run_wait_db(settings, timeout)
        elif command_name == "provision":
            await run_provision(settings)
        elif command_name == "migrate":
            await run_migrate()
        elif command_name == "seed-admin":
            await run_seed_admin(settings)
        else:
            await run_bootstrap(settings, timeout)
    finally:
        await dispose_engine()


def build_parser() -> argparse.ArgumentParser:
    """Argument parser for the CLI."""
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("wait-db", "provision", "migrate", "seed-admin", "bootstrap"):
        child = sub.add_parser(name)
        if name in {"wait-db", "bootstrap"}:
            child.add_argument(
                "--timeout",
                type=float,
                default=DEFAULT_WAIT_SECONDS,
                help="seconds to wait for PostgreSQL (default: %(default)s)",
            )
    account = {
        "create-user": ("--email", "--name"),
        "set-password": ("--email",),
        "disable": ("--email",),
        "enable": ("--email",),
    }
    for name, options in account.items():
        child = sub.add_parser(name)
        for option in options:
            child.add_argument(option, required=True)
        if name in {"create-user", "set-password"}:
            child.add_argument(
                "--password-stdin",
                action="store_true",
                help="read the password from stdin instead of prompting",
            )
    sub.add_parser("list-users")
    sub.add_parser("openapi", help="print the OpenAPI schema as JSON")
    return parser


def print_openapi() -> None:
    """Write the OpenAPI schema as JSON to stdout (no server, no database)."""
    from app.main import app  # imported lazily: building the app is not free

    sys.stdout.write(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns a process exit code."""
    args = build_parser().parse_args(argv)
    if args.command == "openapi":
        print_openapi()
        return 0
    configure_logging(get_settings().log_level)
    try:
        password = ""
        if args.command == "create-user":
            TypeAdapter(EmailStr).validate_python(args.email)
        if args.command in {"create-user", "set-password"}:
            password = read_password(args.password_stdin)
            auth.validate_new_password(password)
        asyncio.run(
            dispatch(
                args.command,
                get_settings(),
                getattr(args, "timeout", 0.0),
                args,
                password,
            )
        )
    except ValidationError:
        logger.error("%s failed: invalid email address", args.command)
        return 1
    except MissingSettingError as exc:
        logger.error("%s failed: %s", args.command, exc)
        return 1
    except (
        auth.PasswordPolicyError,
        user_db.UserExistsError,
        user_db.UserNotFoundError,
        user_db.LastActiveUserError,
    ) as exc:
        logger.error("%s failed: %s", args.command, exc)
        return 1
    except provisioning.ProvisionError as exc:
        logger.error("%s failed: %s", args.command, exc)
        return 1
    except (user_db.UserStoreUnavailableError, DBAPIError, OSError) as exc:
        logger.error("%s failed: database error (%s)", args.command, type(exc).__name__)
        return 1
    logger.info("%s finished", args.command)
    return 0


if __name__ == "__main__":
    sys.exit(main())
