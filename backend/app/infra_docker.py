"""
Docker client wrapper for container management.
"""

import asyncio
import functools
import logging
import threading
import time
from collections.abc import Callable
from typing import Any, Literal

import docker
from docker.errors import APIError, DockerException, NotFound
from docker.models.containers import Container

from app.config import settings

logger = logging.getLogger(__name__)

RETRY_BACKOFF_SECONDS = 2.0


class DockerUnavailableError(Exception):
    """The Docker daemon cannot be reached (mapped to HTTP 503 centrally)."""


def translate_unavailable[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Turn connection-level Docker failures into ``DockerUnavailableError``.

    API errors (the daemon answered with an error) are not "unavailable" and
    propagate unchanged. The cached client is dropped so the next call retries.
    """

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return func(*args, **kwargs)
        except APIError:
            raise
        except (DockerException, OSError) as exc:
            DockerClient.reset()
            logger.warning("Docker request failed (%s)", type(exc).__name__)
            raise DockerUnavailableError("Docker is unavailable") from exc

    return wrapper


class DockerClient:
    """Singleton Docker client wrapper."""

    _client: docker.DockerClient | None = None

    _lock = threading.Lock()
    _last_failure: float | None = None

    @classmethod
    def initialize(cls) -> None:
        """Connect to the daemon; raises ``DockerUnavailableError`` on failure."""
        with cls._lock:
            now = time.monotonic()
            if (
                cls._last_failure is not None
                and now - cls._last_failure < RETRY_BACKOFF_SECONDS
            ):
                raise DockerUnavailableError("Docker is unavailable")
            try:
                client = docker.from_env(
                    timeout=settings.service_request_timeout_seconds
                )
                client.ping()
            except (DockerException, OSError) as exc:
                cls._client = None
                cls._last_failure = now
                logger.warning("Docker daemon unreachable (%s)", type(exc).__name__)
                raise DockerUnavailableError("Docker is unavailable") from exc
            cls._client = client
            cls._last_failure = None
            logger.info("Docker daemon connected")

    @classmethod
    def reset(cls) -> None:
        """Drop the cached client so the next call reconnects."""
        client, cls._client = cls._client, None
        if client is not None:
            try:
                client.close()
            except (DockerException, OSError):
                logger.debug("Docker client close failed")

    @classmethod
    def close(cls) -> None:
        """Close Docker client (application shutdown)."""
        if cls._client is not None:
            cls.reset()
            logger.debug("Docker client closed")

    @classmethod
    def get_client(cls) -> docker.DockerClient:
        """Return the client, connecting lazily on first use or after a failure."""
        if cls._client is None:
            cls.initialize()
        assert cls._client is not None
        return cls._client

    @classmethod
    @translate_unavailable
    def ping(cls) -> None:
        """Verify the daemon answers (readiness probe)."""
        cls.get_client().ping()

    @classmethod
    @translate_unavailable
    def list_containers(cls, all: bool = True) -> list[Container]:
        """List only containers declared in the Infra Hub registry."""
        containers = cls.get_client().containers.list(all=all)
        allowed = cls.allowed_container_names()
        return [container for container in containers if container.name in allowed]

    @classmethod
    @translate_unavailable
    def get_container(cls, container_id: str) -> Container | None:
        """Get container by ID or name."""
        try:
            return cls.get_client().containers.get(container_id)
        except NotFound:
            logger.debug("Container not found: %s", container_id)
            return None

    @classmethod
    def allowed_container_names(cls) -> set[str]:
        """Return the exact containers controlled by Infra Hub."""
        return {
            settings.postgres_container_name,
            settings.pgadmin_container_name,
            settings.redis_container_name,
            settings.redisinsight_container_name,
            settings.mongodb_container_name,
            settings.mongo_express_container_name,
            settings.qdrant_container_name,
            settings.rustfs_container_name,
            settings.neo4j_container_name,
            settings.opensearch_container_name,
            settings.opensearch_dashboards_container_name,
        }

    @classmethod
    def service_name_for_container(cls, container_name: str) -> str:
        """Resolve a managed primary/admin container to its service key."""
        mappings = {
            settings.postgres_container_name: settings.postgres_service_name,
            settings.pgadmin_container_name: settings.postgres_service_name,
            settings.redis_container_name: settings.redis_service_name,
            settings.redisinsight_container_name: settings.redis_service_name,
            settings.mongodb_container_name: settings.mongodb_service_name,
            settings.mongo_express_container_name: settings.mongodb_service_name,
            settings.qdrant_container_name: settings.qdrant_service_name,
            settings.rustfs_container_name: settings.rustfs_service_name,
            settings.neo4j_container_name: settings.neo4j_service_name,
            settings.opensearch_container_name: settings.opensearch_service_name,
            settings.opensearch_dashboards_container_name: settings.opensearch_service_name,
        }
        return mappings[container_name]

    @classmethod
    async def perform_action(
        cls,
        container_id: str,
        action: Literal["start", "stop", "restart"],
        timeout: float = 30.0,
        allow_already_target: bool = False,
    ) -> dict[str, Any]:
        """Run a Docker action and wait for its observable postcondition."""
        try:
            container = await asyncio.to_thread(cls.get_container, container_id)
        except DockerException as exc:
            raise RuntimeError("Docker operation failed") from exc
        if container is None or container.name not in cls.allowed_container_names():
            raise LookupError("Infra Hub container not found")
        before_started = container.attrs.get("State", {}).get("StartedAt")
        before_running = bool(container.attrs.get("State", {}).get("Running"))
        already_target = (action == "start" and before_running) or (
            action == "stop" and not before_running
        )
        if already_target and allow_already_target:
            state = container.attrs.get("State", {})
            health = state.get("Health", {}).get("Status")
            return {
                "name": container.name,
                "state": state.get("Status", "unknown"),
                "healthy": health == "healthy" if health else before_running,
                "health": health or ("running" if before_running else "none"),
            }
        if already_target or (action == "restart" and not before_running):
            raise ValueError("Container is already in an incompatible state")
        try:
            await asyncio.to_thread(getattr(container, action))
        except APIError as exc:
            raise RuntimeError("Docker operation failed") from exc
        except (DockerException, OSError) as exc:
            cls.reset()
            raise DockerUnavailableError("Docker is unavailable") from exc

        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            try:
                await asyncio.to_thread(container.reload)
            except (DockerException, OSError) as exc:
                cls.reset()
                raise DockerUnavailableError("Docker is unavailable") from exc
            state = container.attrs.get("State", {})
            running = bool(state.get("Running"))
            started = state.get("StartedAt")
            reached = (
                (action == "stop" and not running)
                or (action == "start" and running)
                or (action == "restart" and running and started != before_started)
            )
            if reached:
                health = state.get("Health", {}).get("Status")
                return {
                    "name": container.name,
                    "state": state.get("Status", "unknown"),
                    "healthy": health == "healthy" if health else running,
                    "health": health or ("running" if running else "none"),
                }
            await asyncio.sleep(0.2)
        raise TimeoutError("Container did not reach the requested state")

    @classmethod
    @translate_unavailable
    def get_container_logs(
        cls, container_id: str, tail: int = 100, since: int | None = None
    ) -> str | None:
        """Container logs (undecodable bytes replaced), or None if it does not exist."""
        container = cls.get_container(container_id)
        if container is None:
            return None
        logs = container.logs(tail=tail, since=since, timestamps=True)
        return (
            logs.decode("utf-8", errors="replace")
            if isinstance(logs, bytes)
            else str(logs)
        )
