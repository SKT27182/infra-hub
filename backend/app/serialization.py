"""Safe JSON conversion for values returned by managed services."""

import base64
import datetime as dt
import ipaddress
import math
import uuid
from decimal import Decimal
from typing import Any

from pydantic import JsonValue

MAX_CELL_BYTES = 10 * 1024
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024
BYTES_PREVIEW = 1024
TRUNCATION_MARK = "...[truncated]"


def _clip(text: str, limit: int = MAX_CELL_BYTES) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text
    return encoded[:limit].decode("utf-8", errors="ignore") + TRUNCATION_MARK


def to_json_safe(value: Any, depth: int = 0) -> JsonValue:
    """Convert ``value`` to JSON-compatible data; unknown types become ``str()``.

    Bytes become a ``\\x`` hex string (truncated), Decimals/UUIDs/addresses/
    timestamps become strings, non-finite floats become strings, and any single
    string is capped at ``MAX_CELL_BYTES``.
    """
    if depth > 16:
        return TRUNCATION_MARK
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, str):
        return _clip(value)
    if isinstance(value, bytes | bytearray | memoryview):
        raw = bytes(value)
        suffix = TRUNCATION_MARK if len(raw) > BYTES_PREVIEW else ""
        return "\\x" + raw[:BYTES_PREVIEW].hex() + suffix
    if isinstance(value, Decimal | uuid.UUID):
        return str(value)
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return str(value)
    if isinstance(
        value,
        ipaddress.IPv4Address
        | ipaddress.IPv6Address
        | ipaddress.IPv4Interface
        | ipaddress.IPv6Interface
        | ipaddress.IPv4Network
        | ipaddress.IPv6Network,
    ):
        return str(value)
    if isinstance(value, dict):
        return {
            _clip(str(k), 256): to_json_safe(v, depth + 1) for k, v in value.items()
        }
    if isinstance(value, list | tuple | set | frozenset):
        items = list(value)[:1000]
        return [to_json_safe(item, depth + 1) for item in items]
    if (
        hasattr(value, "lower")
        and hasattr(value, "upper")
        and hasattr(value, "isempty")
    ):
        # asyncpg.Range
        return {
            "lower": to_json_safe(value.lower, depth + 1),
            "upper": to_json_safe(value.upper, depth + 1),
            "lower_inc": bool(value.lower_inc),
            "upper_inc": bool(value.upper_inc),
            "empty": bool(value.isempty),
        }
    return _clip(str(value))


def decode_bytes(value: bytes) -> JsonValue:
    """UTF-8 text when valid, else ``{"base64": ...}`` (Redis values)."""
    try:
        return _clip(value.decode("utf-8"))
    except UnicodeDecodeError:
        encoded = base64.b64encode(value[:MAX_CELL_BYTES]).decode("ascii")
        return {"base64": encoded, "truncated": len(value) > MAX_CELL_BYTES}
