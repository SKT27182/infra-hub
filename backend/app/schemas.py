"""Shared request and response models for the services API."""

from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
)

MAX_VECTOR_DIMENSIONS = 65_536


class Model(BaseModel):
    """Base for request models: reject unknown fields."""

    model_config = ConfigDict(extra="forbid")


class ResourceCreated(BaseModel):
    """Body of a 201 response for create endpoints."""

    name: str


class AdminAccess(BaseModel):
    """How to reach the service's admin UI."""

    url: str
    instructions: list[str]
    api_key_required: bool = False
    login: dict[str, str] | None = None


class AdminContainerStatus(BaseModel):
    """Runtime status for a detachable admin UI container."""

    container_name: str
    running: bool
    healthy: bool
    status: str = "unknown"


class ServiceStatus(BaseModel):
    """Docker-derived status of one managed service."""

    name: str
    display_name: str
    running: bool
    healthy: bool
    container_id: str | None = None
    container_name: str | None = None
    status: str = "unknown"
    ports: list[str] = []
    admin_url: str | None = None
    admin: AdminContainerStatus | None = None


class ServiceListResponse(BaseModel):
    services: list[ServiceStatus]
    total: int
    healthy: int
    unhealthy: int


class ServiceHealthDetails(BaseModel):
    status: str
    running: bool


class ServiceHealthResponse(BaseModel):
    healthy: bool
    message: str
    details: ServiceHealthDetails


class ContainerActionResult(BaseModel):
    name: str
    state: str
    healthy: bool
    health: str


class ServiceActionResponse(BaseModel):
    success: bool
    action: Literal["start", "stop", "restart"]
    service: str
    containers: list[ContainerActionResult]
    message: str


class ServiceLogsResponse(BaseModel):
    service: str
    logs: str
    lines: int


class PublishedPort(BaseModel):
    """A container port published on the host (a real Docker port binding)."""

    host_ip: str
    host_port: int
    container_port: int
    protocol: str


class ContainerSummary(BaseModel):
    id: str
    name: str
    image: str
    status: str
    state: str
    created: str | None
    ports: list[str]
    published: list[PublishedPort]
    labels: dict[str, str]


class ContainerHealthItem(BaseModel):
    name: str
    status: str
    healthy: bool
    id: str


class ContainersHealthResponse(BaseModel):
    """Overall health ignores stopped on-demand admin UIs (reported separately)."""

    status: Literal["healthy", "unhealthy"]
    containers: list[ContainerHealthItem]
    on_demand: list[ContainerHealthItem]


class LiveResponse(BaseModel):
    status: Literal["ok"]
    version: str


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "fail"]]


class OverviewMetric(BaseModel):
    label: str
    value: int | None


class ServiceOverview(BaseModel):
    name: str
    display_name: str
    status: ServiceStatus
    metric: OverviewMetric
    version: str | None
    connection_url: str | None


class ServicesOverviewResponse(BaseModel):
    services: list[ServiceOverview]


class InfoBase(BaseModel):
    status: ServiceStatus
    admin_access: AdminAccess


def _vector_ok(values: list[float]) -> list[float]:
    return values


Vector = Annotated[
    list[Annotated[StrictInt | StrictFloat, Field(allow_inf_nan=False)]],
    Field(min_length=1, max_length=MAX_VECTOR_DIMENSIONS),
    AfterValidator(_vector_ok),
]


class NoParams(Model):
    pass
