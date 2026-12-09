"""Infra Hub v2 FastAPI application."""

import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import __version__
from app.config import Settings, settings
from app.db.session import dispose_engine
from app.errors import ServiceError
from app.infra_docker import DockerClient, DockerUnavailableError
from app.logging_config import configure_logging, request_id_var
from app.routers import auth, health, services
from app.services.registry import close_all

configure_logging(settings.log_level)
logger = logging.getLogger(__name__)
access_logger = logging.getLogger("infra_hub.access")

API_PREFIX = "/api/v2"
REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
ERROR_CODES = {
    401: "authentication_required",
    403: "forbidden",
    404: "not_found",
    409: "invalid_transition",
    429: "rate_limited",
    502: "upstream_failure",
    503: "service_unavailable",
    504: "operation_timeout",
}


def _request_id(scope: Scope) -> str:
    state = scope.get("state") or {}
    return str(state.get("request_id", "unknown"))


class RequestIdMiddleware:
    """Attach a request id (sane incoming X-Request-ID or a fresh uuid4)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers", [])).get(b"x-request-id", b"")
        candidate = incoming.decode("latin-1")
        request_id = candidate if _REQUEST_ID_RE.fullmatch(candidate) else str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_var.set(request_id)

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)


class AccessLogMiddleware:
    """One INFO record per request (path without query string)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status_code = 500

        async def capture(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            client = scope.get("client")
            access_logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                    "client": client[0] if client else None,
                },
            )


class RequestBodyTooLarge(Exception):
    """Raised while consuming a request that exceeds the configured ceiling."""


def _limit_label(limit: int) -> str:
    mib = 1024 * 1024
    if limit % mib == 0:
        return f"{limit // mib} MiB"
    return f"{limit // 1024} KiB" if limit % 1024 == 0 else f"{limit} bytes"


class RequestSizeLimitMiddleware:
    """Enforce the request-body ceiling even for chunked HTTP requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = settings.max_request_body_bytes
        consumed = 0
        content_length = dict(scope.get("headers", [])).get(b"content-length")

        async def reject() -> None:
            response = JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": "request_too_large",
                        "message": f"Request body exceeds {_limit_label(limit)}",
                        "request_id": _request_id(scope),
                    }
                },
            )
            await response(scope, receive, send)

        if content_length:
            try:
                if int(content_length) > limit:
                    await reject()
                    return
            except ValueError:
                await reject()
                return

        started = False
        rejected = False

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if rejected:
                return  # the app is failing on the truncated body; 413 already sent
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        async def limited_receive() -> Message:
            nonlocal consumed, rejected
            if rejected:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > limit:
                    if started:
                        raise RequestBodyTooLarge
                    # Answer 413 here: FastAPI would otherwise wrap the failure
                    # as a generic 400 body-parsing error for chunked uploads.
                    await reject()
                    rejected = True
                    return {"type": "http.disconnect"}
            return message

        try:
            await self.app(scope, limited_receive, guarded_send)
        except RequestBodyTooLarge:
            if not rejected:
                await reject()
        except BaseExceptionGroup as exc:
            if exc.subgroup(RequestBodyTooLarge) is None and not rejected:
                raise
            if not rejected:
                await reject()
        except Exception:
            if not rejected:
                raise


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Docker connects lazily on first use so the API starts without a daemon.
    yield
    DockerClient.close()
    await close_all()
    await dispose_engine()


def _envelope(code: str, message: str, request: Request) -> dict[str, Any]:
    request_id = getattr(request.state, "request_id", "unknown")
    return {"error": {"code": code, "message": message, "request_id": request_id}}


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Return the stable v2 error envelope."""
        message = exc.detail if isinstance(exc.detail, str) else "Request failed"
        code = ERROR_CODES.get(exc.status_code, "request_failed")
        if request.url.path.startswith(
            (f"{API_PREFIX}/containers", f"{API_PREFIX}/services")
        ):
            if exc.status_code == 504:
                code = "container_timeout"
            elif exc.status_code == 502:
                code = "container_operation_failed"
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content=_envelope(code, message, request),
        )

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError) -> JSONResponse:
        """Typed adapter errors share one mapping to the v2 envelope."""
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(exc.code, exc.message, request),
        )

    @app.exception_handler(DockerUnavailableError)
    async def docker_unavailable(
        request: Request, exc: DockerUnavailableError
    ) -> JSONResponse:
        """Single mapping for every Docker-backed endpoint."""
        return JSONResponse(
            status_code=503,
            content=_envelope("service_unavailable", "Docker is unavailable", request),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Return validation failures without echoing request values."""
        return JSONResponse(
            status_code=422,
            content=_envelope("validation_error", "Request validation failed", request),
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        """Log unexpected failures and return no internal exception details."""
        logger.error(
            "Unhandled request failure",
            exc_info=exc,
            extra={"request_id": getattr(request.state, "request_id", "unknown")},
        )
        return JSONResponse(
            status_code=500,
            content=_envelope(
                "internal_error", "The request could not be completed", request
            ),
        )


def create_app(config: Settings = settings) -> FastAPI:
    """Build the application (docs are served only in development)."""
    development = config.environment == "development"
    app = FastAPI(
        title="Infra Hub API",
        version=__version__,
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if development else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if development else None,
    )
    # Middleware added last is outermost: request id -> CORS -> size limit.
    app.add_middleware(RequestSizeLimitMiddleware)
    if config.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=config.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Accept"],
        )
    app.add_middleware(AccessLogMiddleware)
    app.add_middleware(RequestIdMiddleware)
    _register_error_handlers(app)

    app.include_router(health.public_router, prefix=API_PREFIX)
    app.include_router(health.router, prefix=API_PREFIX, tags=["Health"])
    app.include_router(services.router, prefix=API_PREFIX, tags=["Services"])
    app.include_router(auth.router, prefix=API_PREFIX)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.debug,
    )
