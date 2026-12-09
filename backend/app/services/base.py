"""
Base service class - Abstract interface for all managed services.
"""

import asyncio
import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from typing import Any, Literal

from docker.errors import DockerException
from pydantic import BaseModel

from app.config import settings
from app.errors import (
    ResourceConflictError,
    ResourceNotFoundError,
    ServiceError,
    UpstreamError,
    UpstreamTimeoutError,
)
from app.infra_docker import DockerClient, DockerUnavailableError
from app.schemas import AdminContainerStatus, ServiceStatus

logger = logging.getLogger(__name__)

DOCKER_UNAVAILABLE_STATUS = "docker_unavailable"


def version_from_image(image: str) -> str | None:
    """Tag of an image reference, without digest or a leading ``v``; None if untagged."""
    reference = image.split("@", 1)[0]
    name, _, tag = reference.rpartition(":")
    if not name or "/" in tag or not tag:
        return None
    return tag[1:] if len(tag) > 1 and tag[0] == "v" and tag[1].isdigit() else tag


class BaseService(ABC):
    """
    Abstract base class for all managed services.

    To add a new service:
    1. Create a new file in services/
    2. Inherit from BaseService
    3. Implement get_info
    4. Register in main.py lifespan handler
    """

    # Service identification
    name: str  # Unique identifier (e.g., "postgres")
    display_name: str  # Human-readable name (e.g., "PostgreSQL")
    container_name: str  # Docker container name (e.g., "infra-postgres")

    # Admin UI configuration
    admin_url: str | None = None  # URL to admin interface
    admin_container: str | None = None  # Admin UI container name

    def get_status(self) -> ServiceStatus:
        """Get current service status from Docker."""
        try:
            container = DockerClient.get_container(self.container_name)
            admin = self._get_admin_status()
        except DockerUnavailableError:
            return ServiceStatus(
                name=self.name,
                display_name=self.display_name,
                running=False,
                healthy=False,
                status=DOCKER_UNAVAILABLE_STATUS,
                admin_url=self.admin_url,
                admin=self._admin_unavailable(),
            )

        if container is None:
            logger.debug("Container not found for service %s", self.name)
            return ServiceStatus(
                name=self.name,
                display_name=self.display_name,
                running=False,
                healthy=False,
                status="not_found",
                admin_url=self.admin_url,
                admin=admin,
            )

        # Parse container status
        status = container.status
        running = status == "running"

        # Health is derived purely from Docker health check if present, else running status
        health_info = container.attrs.get("State", {}).get("Health", {})
        healthy = health_info.get("Status") == "healthy" if health_info else running

        if running and not healthy:
            logger.warning("Service %s running but unhealthy", self.name)

        # Get ports
        ports = []
        port_bindings = container.attrs.get("NetworkSettings", {}).get("Ports", {})
        for container_port, bindings in port_bindings.items():
            if bindings:
                for binding in bindings:
                    host_port = binding.get("HostPort", "")
                    if host_port:
                        ports.append(f"{host_port}:{container_port}")

        return ServiceStatus(
            name=self.name,
            display_name=self.display_name,
            running=running,
            healthy=healthy,
            container_id=container.short_id,
            container_name=self.container_name,
            status=status,
            ports=ports,
            admin_url=self.admin_url,
            admin=admin,
        )

    @property
    @abstractmethod
    def connection_url(self) -> str:
        """Public, secret-free connection URL for other projects on this machine."""

    def image_version(self) -> str | None:
        """Version taken from the container image tag (``postgres:18.7`` -> ``18.7``)."""
        try:
            container = DockerClient.get_container(self.container_name)
        except DockerUnavailableError:
            return None
        if container is None:
            return None
        return version_from_image(
            str(container.attrs.get("Config", {}).get("Image", ""))
        )

    def _admin_unavailable(self) -> AdminContainerStatus | None:
        if not self.admin_container:
            return None
        return AdminContainerStatus(
            container_name=self.admin_container,
            running=False,
            healthy=False,
            status=DOCKER_UNAVAILABLE_STATUS,
        )

    def _get_admin_status(self) -> AdminContainerStatus | None:
        """Get status for the configured detachable admin UI, if any."""
        if not self.admin_container:
            return None
        container = DockerClient.get_container(self.admin_container)
        if container is None:
            return AdminContainerStatus(
                container_name=self.admin_container,
                running=False,
                healthy=False,
                status="not_found",
            )
        status = container.status
        running = status == "running"
        health_info = container.attrs.get("State", {}).get("Health", {})
        healthy = health_info.get("Status") == "healthy" if health_info else running
        return AdminContainerStatus(
            container_name=self.admin_container,
            running=running,
            healthy=healthy,
            status=status,
        )

    # --- adapter contract --------------------------------------------------

    @abstractmethod
    async def get_info(self) -> BaseModel:
        """Detailed service information (typed per service)."""

    @abstractmethod
    async def overview_metric(self) -> tuple[str, int]:
        """One cheap headline metric as (label, value)."""

    async def close(self) -> None:
        """Release pooled clients (application shutdown)."""
        return None

    @asynccontextmanager
    async def upstream(self, timeout: float | None = None) -> AsyncIterator[None]:
        """Bound an external call by a timeout and map failures to domain errors.

        ``ServiceError`` passes through; timeouts become 504; anything else is a
        502 with a safe message (only the exception type is logged).
        """
        limit = timeout or settings.service_request_timeout_seconds
        try:
            async with asyncio.timeout(limit):
                yield
        except ServiceError:
            raise
        except TimeoutError:
            raise UpstreamTimeoutError(
                f"{self.display_name} request timed out"
            ) from None
        except Exception as exc:  # noqa: BLE001 - adapter boundary; type is logged
            logger.error(
                "%s request failed (%s)", self.display_name, type(exc).__name__
            )
            raise UpstreamError(f"{self.display_name} request failed") from None

    async def bounded[T](
        self, awaitable: Awaitable[T], timeout: float | None = None
    ) -> T:
        """Await ``awaitable`` inside :meth:`upstream`."""
        async with self.upstream(timeout):
            return await awaitable

    # --- container actions ---------------------------------------------------

    async def action(
        self, action: Literal["start", "stop", "restart"]
    ) -> list[dict[str, Any]]:
        """Apply an action to the primary container and, if present, the admin UI.

        Only the primary container is mandatory: a missing admin container is
        skipped (logged at debug).
        """
        targets = [self.container_name]
        if self.admin_container:
            if action == "stop":
                targets.insert(0, self.admin_container)
            else:
                targets.append(self.admin_container)
        results: list[dict[str, Any]] = []
        try:
            for target in targets:
                optional = target == self.admin_container
                target_action = action
                if action == "restart" and optional:
                    admin = await asyncio.to_thread(DockerClient.get_container, target)
                    if admin is None:
                        logger.debug(
                            "Admin container %s does not exist; skipped", target
                        )
                        continue
                    if admin.status != "running":
                        target_action = "start"
                try:
                    results.append(
                        await DockerClient.perform_action(
                            target, target_action, allow_already_target=True
                        )
                    )
                except LookupError:
                    if not optional:
                        raise
                    logger.debug("Admin container %s does not exist; skipped", target)
        except LookupError:
            raise ResourceNotFoundError(
                f"{self.display_name} container not found"
            ) from None
        except TimeoutError:
            raise UpstreamTimeoutError("Container action timed out") from None
        except ValueError as exc:
            raise ResourceConflictError(str(exc)) from None
        except RuntimeError:
            raise UpstreamError("Container action failed") from None
        return results

    async def admin_action(self, action: Literal["start", "stop"]) -> dict[str, Any]:
        """Start or stop only the detachable admin UI container."""
        if not self.admin_container:
            raise ResourceNotFoundError(
                f"Service {self.name} has no separate admin container"
            )
        try:
            if action == "start":
                primary = await asyncio.to_thread(
                    DockerClient.get_container, self.container_name
                )
                if primary is None or primary.status != "running":
                    raise ResourceConflictError(
                        f"Service {self.name} must be running before its admin UI can start"
                    )
            return await DockerClient.perform_action(
                self.admin_container, action, allow_already_target=True
            )
        except LookupError:
            raise ResourceNotFoundError("Admin UI container not found") from None
        except TimeoutError:
            raise UpstreamTimeoutError("Container action timed out") from None
        except ValueError as exc:
            raise ResourceConflictError(str(exc)) from None
        except RuntimeError:
            raise UpstreamError("Container action failed") from None

    def get_logs(self, tail: int = 100) -> str:
        """Service container logs (bounded tail); 404 if the container is missing."""
        try:
            logs = DockerClient.get_container_logs(self.container_name, tail=tail)
        except DockerException:
            raise UpstreamError("Could not read container logs") from None
        if logs is None:
            raise ResourceNotFoundError(f"{self.display_name} container not found")
        return logs
