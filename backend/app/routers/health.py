import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from sqlalchemy import text

from app import __version__
from app.config import settings
from app.db.session import get_engine
from app.errors import (
    ResourceConflictError,
    ResourceNotFoundError,
    UpstreamError,
    UpstreamTimeoutError,
)
from app.infra_docker import DockerClient
from app.schemas import (
    ContainerHealthItem,
    ContainersHealthResponse,
    ContainerSummary,
    LiveResponse,
    PublishedPort,
    ReadyResponse,
    ServiceActionResponse,
)
from app.services.auth import get_current_user
from app.validators import ContainerIdentifier

logger = logging.getLogger(__name__)

READY_CHECK_TIMEOUT_SECONDS = 2.0
ADMIN_CONTAINERS = frozenset(
    {
        settings.pgadmin_container_name,
        settings.redisinsight_container_name,
        settings.mongo_express_container_name,
        settings.opensearch_dashboards_container_name,
    }
)

public_router = APIRouter(tags=["Health"])
router = APIRouter(dependencies=[Depends(get_current_user)])


@public_router.get("/health/live", response_model=LiveResponse)
async def liveness() -> LiveResponse:
    """Process liveness; performs no dependency checks."""
    return LiveResponse(status="ok", version=__version__)


async def check_database() -> None:
    """``SELECT 1`` through the application-role engine."""
    async with get_engine().connect() as conn:
        await conn.execute(text("SELECT 1"))


async def check_docker() -> None:
    """Ping the Docker daemon."""
    await asyncio.to_thread(DockerClient.ping)


READINESS_CHECKS: dict[str, Callable[[], Awaitable[None]]] = {
    "database": check_database,
    "docker": check_docker,
}


async def _run_check(name: str, check: Callable[[], Awaitable[None]]) -> bool:
    try:
        await asyncio.wait_for(check(), timeout=READY_CHECK_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001 - a probe must never raise; type is logged
        logger.warning("Readiness check %s failed (%s)", name, type(exc).__name__)
        return False
    return True


@public_router.get(
    "/health/ready",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse}},
)
async def readiness(response: Response) -> ReadyResponse:
    """Dependency readiness (database and Docker); exposes no detail."""
    names = list(READINESS_CHECKS)
    outcomes = await asyncio.gather(
        *(_run_check(name, READINESS_CHECKS[name]) for name in names)
    )
    checks = {
        name: "ok" if ok else "fail" for name, ok in zip(names, outcomes, strict=True)
    }
    ready = all(outcomes)
    if not ready:
        response.status_code = 503
    return ReadyResponse.model_validate(
        {"status": "ready" if ready else "not_ready", "checks": checks}
    )


def _health_item(container: Any) -> ContainerHealthItem:
    state = container.attrs.get("State", {})
    health = state.get("Health", {})
    healthy = (
        health.get("Status") == "healthy" if health else container.status == "running"
    )
    return ContainerHealthItem(
        name=container.name,
        status=container.status,
        healthy=healthy,
        id=container.short_id,
    )


def _is_on_demand(container: Any) -> bool:
    """Admin UIs (profile ``admin``) are started on demand."""
    return container.name in ADMIN_CONTAINERS


@router.get("/containers/health", response_model=ContainersHealthResponse)
async def check_all_health() -> ContainersHealthResponse:
    """Health of the managed containers; stopped admin UIs are reported separately."""
    containers = await asyncio.to_thread(DockerClient.list_containers, all=True)
    core: list[ContainerHealthItem] = []
    on_demand: list[ContainerHealthItem] = []
    for container in containers:
        item = _health_item(container)
        if _is_on_demand(container) and container.status != "running":
            on_demand.append(item)
        else:
            core.append(item)
    overall: Literal["healthy", "unhealthy"] = (
        "healthy" if all(c.healthy for c in core) else "unhealthy"
    )
    logger.debug("Health check: %s (%d containers)", overall, len(core))
    return ContainersHealthResponse(
        status=overall, containers=core, on_demand=on_demand
    )


def published_ports(bindings: dict[str, Any] | None) -> list[PublishedPort]:
    """Host bindings from Docker's ``NetworkSettings.Ports`` (internal-only ports are omitted).

    Docker lists a port twice when it is bound on IPv4 and IPv6; the IPv6 duplicate is
    dropped so each published port appears once.
    """
    found: list[PublishedPort] = []
    for key, entries in (bindings or {}).items():
        port, _, protocol = key.partition("/")
        for entry in entries or []:
            try:
                found.append(
                    PublishedPort(
                        host_ip=str(entry.get("HostIp", "")),
                        host_port=int(entry["HostPort"]),
                        container_port=int(port),
                        protocol=protocol or "tcp",
                    )
                )
            except (KeyError, ValueError):
                continue
    ipv4 = {
        (p.host_port, p.container_port, p.protocol)
        for p in found
        if ":" not in p.host_ip
    }
    found = [
        p
        for p in found
        if ":" not in p.host_ip
        or (p.host_port, p.container_port, p.protocol) not in ipv4
    ]
    return sorted(found, key=lambda p: (p.container_port, p.protocol, p.host_ip))


@router.get("/containers", response_model=list[ContainerSummary])
async def list_containers(all: bool = True) -> list[ContainerSummary]:
    """List the managed Docker containers."""
    containers = await asyncio.to_thread(DockerClient.list_containers, all=all)
    return [
        ContainerSummary(
            id=c.short_id,
            name=c.name,
            # attrs avoid an extra API call (and ImageNotFound for removed images).
            image=str(c.attrs.get("Config", {}).get("Image") or "unknown"),
            status=c.status,
            state=c.attrs.get("State", {}).get("Status", "unknown"),
            created=c.attrs.get("Created"),
            ports=list(c.attrs.get("NetworkSettings", {}).get("Ports", {}).keys()),
            published=published_ports(c.attrs.get("NetworkSettings", {}).get("Ports")),
            labels={
                key: value
                for key, value in c.labels.items()
                if key in {"com.docker.compose.project", "com.docker.compose.service"}
            },
        )
        for c in containers
    ]


@router.get("/containers/infra", response_model=list[ContainerSummary])
async def list_infra_containers() -> list[ContainerSummary]:
    """List only infra containers."""
    return await list_containers(all=True)


@router.post("/containers/{container_id}/start", response_model=ServiceActionResponse)
async def start_container(container_id: ContainerIdentifier) -> ServiceActionResponse:
    return await _container_action(container_id, "start")


@router.post("/containers/{container_id}/stop", response_model=ServiceActionResponse)
async def stop_container(container_id: ContainerIdentifier) -> ServiceActionResponse:
    return await _container_action(container_id, "stop")


@router.post("/containers/{container_id}/restart", response_model=ServiceActionResponse)
async def restart_container(container_id: ContainerIdentifier) -> ServiceActionResponse:
    return await _container_action(container_id, "restart")


async def _container_action(
    container_id: str, action: Literal["start", "stop", "restart"]
) -> ServiceActionResponse:
    try:
        result = await DockerClient.perform_action(container_id, action)
    except LookupError:
        raise ResourceNotFoundError("Infra Hub container not found") from None
    except TimeoutError:
        raise UpstreamTimeoutError("Container action timed out") from None
    except ValueError as exc:
        raise ResourceConflictError(str(exc)) from None
    except RuntimeError:
        raise UpstreamError("Container action failed") from None
    return ServiceActionResponse.model_validate(
        {
            "success": True,
            "action": action,
            "service": DockerClient.service_name_for_container(result["name"]),
            "containers": [result],
            "message": f"Container {action} completed",
        }
    )
