#!/usr/bin/env python3
"""Resolve and validate Compose's host data directory (stdlib only)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from configure_env import EnvFormatError, parse_env

logger = logging.getLogger("data_dir")


class DataDirError(ValueError):
    """An unsafe or unusable host data directory."""


def resolve_data_dir(value: str | None, root: Path, home: Path | None = None) -> Path:
    """Resolve against the repo root, rejecting unsafe paths and symlink aliases."""
    raw = value or "data"
    if any(char.isspace() or char in ":$\x00" for char in raw):
        raise DataDirError("DATA_DIR must not contain whitespace, ':', '$' or NUL")
    root = root.resolve()
    try:
        candidate = Path(raw).expanduser()
        path = (candidate if candidate.is_absolute() else root / candidate).resolve()
    except (OSError, RuntimeError) as exc:
        raise DataDirError("DATA_DIR cannot be resolved") from exc
    protected = [root / name for name in ("backend", "frontend", "infra", "scripts")]
    if path in (Path(path.anchor), (home or Path.home()).resolve(), root) or any(
        path.is_relative_to(directory) for directory in protected
    ):
        raise DataDirError(
            "DATA_DIR must not be /, home, the repo root or a source directory"
        )
    if any(char.isspace() or char in ":$\x00" for char in str(path)):
        raise DataDirError("resolved DATA_DIR contains a forbidden character")
    if path.exists() and not path.is_dir():
        raise DataDirError("DATA_DIR must be a directory")
    return path


def configured_value(env_file: Path) -> str | None:
    """Read DATA_DIR using the same restricted dotenv parser as configure."""
    if not env_file.is_file():
        return None
    return next(
        (
            line.value
            for line in parse_env(env_file.read_text(encoding="utf-8"), str(env_file))
            if line.key == "DATA_DIR"
        ),
        None,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Write an absolute validated path; report errors without echoing input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--value", default=None)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        value = args.value
        if value is None:
            value = os.environ.get("DATA_DIR")
        if value is None:
            value = configured_value(args.env_file)
        path = resolve_data_dir(value, args.root)
    except (DataDirError, EnvFormatError, OSError) as exc:
        # EnvFormatError contains only line/key context, never credential values.
        logger.error("DATA_DIR: %s", exc)
        return 2
    sys.stdout.write(str(path) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
