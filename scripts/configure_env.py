#!/usr/bin/env python3
"""Create or update the repository ``.env`` from ``.env.example``.

Standard library only, so it can run before any dependency is installed.

Behaviour
---------
* The layout (comments, order) of ``.env.example`` is reproduced in ``.env``.
* Existing values are never rotated. Custom keys that are not in the template
  are kept and appended after the template keys, in their original order.
* Missing keys are filled from the template default. Keys listed in
  ``GENERATED_KEYS`` get a random value when missing or blank.
* A blank value is "intentional" only when the template default is blank too
  (e.g. ``CORS_ORIGINS=``); otherwise a blank value counts as missing.
* Only variable names and the file path are logged, never values.

Supported dotenv subset (identical results in python-dotenv, Docker Compose
and Vite ``loadEnv``; verified by backend/tests/test_configure_env.py)
---------------------------------------------------------------------
* ``KEY=value`` lines, full-line ``#`` comments and blank lines.
* ``KEY`` matches ``[A-Za-z_][A-Za-z0-9_]*``; an ``export`` prefix is rejected.
* Values may be wrapped in single or double quotes. Unquoted values may not
  contain whitespace, ``#``, quotes or ``$``. Double-quoted values may not
  contain ``"``, a backslash or ``$`` (no escape handling). Single-quoted
  values are literal.
* ``$`` is not allowed anywhere: Vite expands ``$VAR`` even inside single
  quotes, so the three consumers would disagree.
* Single quotes and line breaks cannot appear in a value (they cannot be
  written portably). The writer emits ``KEY=`` for empty values and wraps a
  value in single quotes when it contains whitespace, ``#``, ``"``, ``=``,
  a backslash or a backtick.
* Multiline or unterminated quoted values are errors; there are no trailing
  comments on value lines.

Usage::

    python3 scripts/configure_env.py            # create/update .env
    python3 scripts/configure_env.py --check    # exit 1 if keys are missing
    python3 scripts/configure_env.py --root DIR # operate on another directory
"""

from __future__ import annotations

import argparse
import fcntl
import logging
import os
import re
import secrets
import stat
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("configure_env")

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
UNQUOTED_FORBIDDEN_RE = re.compile(r"[\s#'\"$]")
DOUBLE_QUOTED_FORBIDDEN_RE = re.compile(r"[\"\\$\r\n]")
NEEDS_QUOTES_RE = re.compile(r"[\s#\"=\\`]")
FORBIDDEN_VALUE_RE = re.compile(r"['$\r\n\x00]")
CUSTOM_HEADER = "# Custom variables (not in .env.example)"

JWT_SECRET_KEY = "JWT_SECRET"
GENERATED_KEYS: tuple[str, ...] = (
    "JWT_SECRET",
    "INITIAL_ADMIN_PASSWORD",
    "INFRA_HUB_DB_MIGRATOR_PASSWORD",
    "INFRA_HUB_DB_APP_PASSWORD",
    "POSTGRES_PASSWORD",
    "PGADMIN_PASSWORD",
    "REDIS_PASSWORD",
    "MONGO_PASSWORD",
    "QDRANT_API_KEY",
    "RUSTFS_SECRET_KEY",
    "NEO4J_PASSWORD",
)


class EnvFormatError(ValueError):
    """Raised when an env file or value is outside the supported subset."""


@dataclass(frozen=True)
class Line:
    """One template/env line: a verbatim comment/blank or a KEY=value pair."""

    raw: str
    key: str | None = None
    value: str | None = None


def generate_value(key: str) -> str:
    """Return a fresh random value for a generated key."""
    if key == JWT_SECRET_KEY:
        return secrets.token_hex(32)
    return secrets.token_urlsafe(24)


def parse_value(raw_value: str, where: str) -> str:
    """Parse the right-hand side of ``KEY=value`` within the supported subset."""
    if raw_value[:1] in {"'", '"'}:
        quote = raw_value[0]
        if len(raw_value) < 2 or raw_value[-1] != quote:
            raise EnvFormatError(f"{where}: unterminated or trailing text after quote")
        inner = raw_value[1:-1]
        if quote == "'":
            if "'" in inner:
                raise EnvFormatError(f"{where}: single quote inside a quoted value")
            return inner
        if DOUBLE_QUOTED_FORBIDDEN_RE.search(inner):
            raise EnvFormatError(
                f"{where}: double-quoted value contains a forbidden character"
            )
        return inner
    if UNQUOTED_FORBIDDEN_RE.search(raw_value):
        raise EnvFormatError(
            f"{where}: unquoted value contains whitespace, '#', quotes or '$'"
        )
    return raw_value


def parse_env(text: str, source: str) -> list[Line]:
    """Parse env text into lines, rejecting anything outside the subset."""
    lines: list[Line] = []
    seen: set[str] = set()
    for number, raw in enumerate(text.splitlines(), start=1):
        where = f"{source}:{number}"
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            lines.append(Line(raw=raw))
            continue
        if re.match(r"^export\s", stripped):
            raise EnvFormatError(f"{where}: 'export' prefix is not supported")
        key, sep, rest = stripped.partition("=")
        if not sep or not KEY_RE.match(key):
            raise EnvFormatError(f"{where}: expected KEY=value")
        if key in seen:
            raise EnvFormatError(f"{where}: duplicate key {key}")
        seen.add(key)
        value = parse_value(rest, f"{where} ({key})")
        lines.append(Line(raw=raw, key=key, value=value))
    return lines


def serialize_value(key: str, value: str) -> str:
    """Return the on-disk form of a value, or raise naming only the key."""
    if FORBIDDEN_VALUE_RE.search(value):
        raise EnvFormatError(
            f"{key}: value contains a single quote, '$' or a line break (unsupported)"
        )
    if value and NEEDS_QUOTES_RE.search(value):
        return f"'{value}'"
    return value


def _values(lines: Sequence[Line]) -> dict[str, str]:
    return {line.key: line.value or "" for line in lines if line.key is not None}


@dataclass(frozen=True)
class Plan:
    """Result of merging a template with an existing env file."""

    text: str
    generated: tuple[str, ...]
    added: tuple[str, ...]
    custom: tuple[str, ...]


def _is_missing(key: str, existing: dict[str, str], template: dict[str, str]) -> bool:
    """True when the key is absent, or blank where a value is required."""
    if key not in existing:
        return True
    required = key in GENERATED_KEYS or template[key] != ""
    return existing[key] == "" and required


def build_plan(
    template_lines: Sequence[Line],
    existing_lines: Sequence[Line],
    generate: Callable[[str], str] = generate_value,
) -> Plan:
    """Merge the template with existing values without rotating anything."""
    template = _values(template_lines)
    existing = _values(existing_lines)
    generated: list[str] = []
    added: list[str] = []
    out: list[str] = []
    for line in template_lines:
        if line.key is None:
            out.append(line.raw)
            continue
        key = line.key
        if not _is_missing(key, existing, template):
            value = existing[key]
        elif key in GENERATED_KEYS:
            value = generate(key)
            generated.append(key)
        else:
            value = template[key]
            if key not in existing:
                added.append(key)
        out.append(f"{key}={serialize_value(key, value)}")
    custom = [k for k in existing if k not in template]
    if custom:
        out.extend(["", CUSTOM_HEADER])
        out.extend(f"{k}={serialize_value(k, existing[k])}" for k in custom)
    return Plan(
        text="\n".join(out) + "\n",
        generated=tuple(generated),
        added=tuple(added),
        custom=tuple(custom),
    )


def missing_keys(
    template_lines: Sequence[Line], existing_lines: Sequence[Line]
) -> list[str]:
    """Keys that are absent, or blank where a value is required."""
    template = _values(template_lines)
    existing = _values(existing_lines)
    return [k for k in template if _is_missing(k, existing, template)]


@contextmanager
def locked(lock_path: Path) -> Iterator[None]:
    """Hold an exclusive advisory lock for the duration of the block."""
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def atomic_write_private(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically with mode 0600."""
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".env.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    path.chmod(0o600)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _load_existing(env_path: Path) -> list[Line]:
    return parse_env(_read(env_path), ".env") if env_path.is_file() else []


def run(root: Path, check: bool) -> int:
    """Run the tool for ``root``; return a process exit code."""
    template_path = root / ".env.example"
    env_path = root / ".env"
    try:
        if not template_path.is_file():
            raise EnvFormatError(f"template not found: {template_path}")
        template_lines = parse_env(_read(template_path), ".env.example")
        if check:
            missing = missing_keys(template_lines, _load_existing(env_path))
            if missing:
                logger.error("Missing or blank required keys in %s:", env_path)
                for key in missing:
                    logger.error("  %s", key)
                return 1
            logger.info("%s is complete", env_path)
            return 0
        with locked(root / ".env.lock"):
            plan = build_plan(template_lines, _load_existing(env_path))
            current = _read(env_path) if env_path.is_file() else None
            if current != plan.text:
                atomic_write_private(env_path, plan.text)
            elif stat.S_IMODE(env_path.stat().st_mode) != 0o600:
                env_path.chmod(0o600)
    except EnvFormatError as exc:
        logger.error("%s", exc)
        return 2
    _report(env_path, plan)
    return 0


def _report(env_path: Path, plan: Plan) -> None:
    logger.info("Environment file: %s", env_path)
    if plan.generated:
        logger.info("Generated: %s", ", ".join(plan.generated))
    if plan.added:
        logger.info("Added from template: %s", ", ".join(plan.added))
    if plan.custom:
        logger.info("Custom keys kept: %s", ", ".join(plan.custom))
    if not (plan.generated or plan.added):
        logger.info("No changes needed")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Create or update the root .env")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="directory containing .env.example (default: repository root)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report missing or blank required keys and write nothing",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    return run(args.root.resolve(), args.check)


if __name__ == "__main__":
    raise SystemExit(main())
