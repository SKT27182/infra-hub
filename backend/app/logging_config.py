"""Structured JSON logging for the API and the CLI.

One JSON object per line on stdout. Files and rotation are the process
runner's concern. Exception *messages* are withheld for third-party exception
types (database and client drivers can echo SQL, parameters or values); the
exception type and stack frames are always logged.
"""

import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from types import TracebackType
from typing import Any

from pythonjsonlogger.json import JsonFormatter

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

HANDLER_MARKER = "_infra_hub_json_handler"
FRAMEWORK_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi")
SQL_LOGGERS = ("sqlalchemy", "sqlalchemy.engine", "alembic")
NOISY_LOGGERS = (
    "neo4j",
    "pymongo",
    "urllib3",
    "opensearch",
    "httpx",
    "docker",
    "asyncio",
)
WITHHELD_MESSAGE = "(message withheld)"


class RequestIdFilter(logging.Filter):
    """Attach the current request id (if any) to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        request_id = request_id_var.get()
        if request_id is not None and not hasattr(record, "request_id"):
            record.request_id = request_id
        return True


def safe_exception_message(exc: BaseException) -> str:
    """Message for first-party exceptions; withheld for third-party ones."""
    module = type(exc).__module__
    if module == "builtins" or module.split(".")[0] == "app":
        return str(exc)
    return WITHHELD_MESSAGE


class JsonLogFormatter(JsonFormatter):
    """JSON lines with stable field names and structured exception data."""

    def add_fields(
        self,
        log_data: dict[str, Any],
        record: logging.LogRecord,
        message_dict: dict[str, Any],
    ) -> None:
        message_dict.pop("exc_info", None)
        super().add_fields(log_data, record, message_dict)
        log_data["timestamp"] = (
            datetime.fromtimestamp(record.created, tz=UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        log_data.pop("exc_info", None)
        log_data.pop("stack_info", None)
        if record.exc_info and record.exc_info[1] is not None:
            exc_type, exc, tb = record.exc_info
            log_data["exc_type"] = (exc_type or type(exc)).__name__
            log_data["exc_message"] = safe_exception_message(exc)
            log_data["stack"] = _format_stack(tb)


def _format_stack(tb: TracebackType | None) -> list[str]:
    return [
        f"{frame.filename}:{frame.lineno} in {frame.name}"
        for frame in traceback.extract_tb(tb)
    ]


class StdoutHandler(logging.StreamHandler[Any]):
    """Writes to whatever ``sys.stdout`` currently is (robust to redirection)."""

    def __init__(self) -> None:
        logging.Handler.__init__(self)

    @property
    def stream(self) -> Any:
        return sys.stdout

    @stream.setter
    def stream(self, _value: Any) -> None:
        return None


def _build_handler() -> logging.Handler:
    handler = StdoutHandler()
    handler.setFormatter(
        JsonLogFormatter(
            "%(levelname)s %(name)s %(message)s",
            rename_fields={"levelname": "level", "name": "logger"},
        )
    )
    handler.addFilter(RequestIdFilter())
    setattr(handler, HANDLER_MARKER, True)
    return handler


def configure_logging(level: str) -> None:
    """Install the JSON handler on the root logger (idempotent)."""
    numeric = logging.getLevelNamesMapping().get(level.upper(), logging.INFO)
    root = logging.getLogger()
    for existing in [h for h in root.handlers if getattr(h, HANDLER_MARKER, False)]:
        root.removeHandler(existing)
    root.addHandler(_build_handler())
    root.setLevel(numeric)

    for name in FRAMEWORK_LOGGERS:
        framework = logging.getLogger(name)
        framework.handlers.clear()
        framework.propagate = True
        framework.setLevel(numeric)
    logging.getLogger("uvicorn.access").disabled = True  # replaced by access log
    # sqlalchemy.engine logs full statements and parameters (role passwords from
    # provisioning, password hashes at runtime). It is therefore never enabled
    # below WARNING, even with LOG_LEVEL=DEBUG; engines also set
    # hide_parameters=True as a second layer.
    for name in SQL_LOGGERS:
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = True
        logging.getLogger(name).setLevel(max(numeric, logging.WARNING))
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(max(numeric, logging.WARNING))
