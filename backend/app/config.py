"""Application configuration loaded from the repository-root ``.env``.

Container and production runs pass real environment variables and no file; a
missing ``.env`` is fine. Secrets are ``SecretStr`` and error output never
echoes input values.
"""

from dataclasses import dataclass
from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, ClassVar, Literal
from urllib.parse import quote

from pydantic import (
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"

Port = Annotated[int, Field(ge=1, le=65535)]
Secret = Annotated[SecretStr, Field(min_length=1)]
OptionalSecret = Secret | None
PoolSize = Annotated[int, Field(ge=1, le=50)]
IDENTIFIER_PATTERN = r"^[a-z_][a-z0-9_]{0,62}$"
Identifier = Annotated[str, StringConstraints(pattern=IDENTIFIER_PATTERN)]
ASYNC_PG_DRIVER = "postgresql+asyncpg"

LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
LOOPBACK_ADDRESS = "127.0.0.1"

# Fixed container listen ports: compose-network addressing uses these.
CONTAINER_PORTS: dict[str, int] = {
    "postgres": 5432,
    "redis": 6379,
    "mongodb": 27017,
    "qdrant": 6333,
    "rustfs": 9000,
    "neo4j": 7687,
    "opensearch": 9200,
}


class MissingSettingError(RuntimeError):
    """A setting needed by this command is not configured (names it, never a value)."""


@dataclass(frozen=True)
class Endpoint:
    """Where the backend process connects to a managed service."""

    host: str
    port: int

    @property
    def address(self) -> str:
        """``host:port`` form."""
        return f"{self.host}:{self.port}"


class Settings(BaseSettings):
    """Typed settings; field names map 1:1 to the variables in ``.env.example``."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Static identifiers (not configurable).
    max_request_body_bytes: ClassVar[int] = 1024 * 1024
    postgres_service_name: ClassVar[str] = "postgres"
    postgres_display_name: ClassVar[str] = "PostgreSQL"
    postgres_container_name: ClassVar[str] = "infra-postgres"
    pgadmin_container_name: ClassVar[str] = "infra-pgadmin"
    redis_service_name: ClassVar[str] = "redis"
    redis_display_name: ClassVar[str] = "Redis"
    redis_container_name: ClassVar[str] = "infra-redis"
    redisinsight_container_name: ClassVar[str] = "infra-redisinsight"
    mongodb_service_name: ClassVar[str] = "mongodb"
    mongodb_display_name: ClassVar[str] = "MongoDB"
    mongodb_container_name: ClassVar[str] = "infra-mongodb"
    mongo_express_container_name: ClassVar[str] = "infra-mongo-express"
    qdrant_service_name: ClassVar[str] = "qdrant"
    qdrant_display_name: ClassVar[str] = "Qdrant"
    qdrant_container_name: ClassVar[str] = "infra-qdrant"
    rustfs_service_name: ClassVar[str] = "rustfs"
    rustfs_display_name: ClassVar[str] = "RustFS"
    rustfs_container_name: ClassVar[str] = "infra-rustfs"
    neo4j_service_name: ClassVar[str] = "neo4j"
    neo4j_display_name: ClassVar[str] = "Neo4j"
    neo4j_container_name: ClassVar[str] = "infra-neo4j"
    opensearch_service_name: ClassVar[str] = "opensearch"
    opensearch_display_name: ClassVar[str] = "OpenSearch"
    opensearch_container_name: ClassVar[str] = "infra-opensearch"
    opensearch_dashboards_container_name: ClassVar[str] = "infra-opensearch-dashboards"

    # General
    environment: Literal["development", "production"] = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: Port = 8888
    web_host: str = "127.0.0.1"
    web_port: Port = 5143
    web_allowed_hosts: str = ""
    cors_origins: Annotated[list[str], NoDecode] = []
    service_public_host: str = "127.0.0.1"
    service_bind_host: str = "127.0.0.1"
    service_network: Literal["host", "compose"] = "host"
    service_request_timeout_seconds: Annotated[float, Field(gt=0, le=120)] = 10.0

    # Authentication
    jwt_secret: Secret
    jwt_issuer: str = "infra-hub"
    jwt_audience: str = "infra-hub-ui"
    access_token_minutes: Annotated[int, Field(ge=1, le=60 * 24 * 30)] = 480
    initial_admin_email: EmailStr = "admin@example.com"
    # Optional: only the seed-admin command needs it (the API container does not get it).
    initial_admin_password: OptionalSecret = None

    # Infra Hub's own database
    infra_hub_db_name: Identifier = "infra_hub"
    infra_hub_db_migrator_user: Identifier = "infra_hub_migrator"
    # Optional: only provision/migrate need it (the API container does not get it).
    infra_hub_db_migrator_password: OptionalSecret = None
    infra_hub_db_app_user: Identifier = "infra_hub_app"
    infra_hub_db_app_password: Secret
    db_pool_size: PoolSize = 5
    db_max_overflow: PoolSize = 5

    # Managed services
    postgres_user: str = "infra_admin"
    postgres_password: Secret
    postgres_db: str = "postgres"
    postgres_port: Port = 54321
    pgadmin_email: EmailStr = "admin@example.com"
    pgadmin_password: Secret
    pgadmin_port: Port = 5050
    redis_password: Secret
    redis_port: Port = 63791
    redisinsight_port: Port = 5540
    mongo_user: str = "infra_admin"
    mongo_password: Secret
    mongo_port: Port = 27018
    mongo_express_port: Port = 8081
    qdrant_api_key: Secret
    qdrant_http_port: Port = 6333
    qdrant_grpc_port: Port = 6334
    rustfs_access_key: str = "infra_admin"
    rustfs_secret_key: Secret
    rustfs_api_port: Port = 9000
    rustfs_console_port: Port = 9001
    neo4j_user: str = "neo4j"
    neo4j_password: Secret
    neo4j_http_port: Port = 7474
    neo4j_bolt_port: Port = 7687
    opensearch_port: Port = 9200
    opensearch_dashboards_port: Port = 5601
    opensearch_java_opts: str = "-Xms512m -Xmx512m"

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> str:
        """Accept standard logging level names in any case."""
        level = str(value).strip().upper()
        if level not in LOG_LEVELS:
            raise ValueError("LOG_LEVEL must be a standard logging level name")
        return level

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: list[str] | str) -> list[str]:
        """Allow CORS origins as a comma-separated string."""
        if isinstance(value, list):
            return value
        return [origin.strip() for origin in value.split(",") if origin.strip()]

    @model_validator(mode="after")
    def validate_security(self) -> Settings:
        """Reject unsafe service binding and weak signing configuration."""
        try:
            bind_is_loopback = ip_address(self.service_bind_host).is_loopback
        except ValueError as exc:
            raise ValueError("SERVICE_BIND_HOST must be an IP address") from exc
        if not bind_is_loopback:
            raise ValueError(
                "OpenSearch and Mongo Express security is disabled; "
                "SERVICE_BIND_HOST must remain loopback"
            )
        if len(self.jwt_secret.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET must contain at least 32 bytes")
        return self

    # --- derived flags -------------------------------------------------------

    @property
    def debug(self) -> bool:
        """True in development (enables uvicorn reload)."""
        return self.environment == "development"

    # --- backend connection addressing --------------------------------------

    def _endpoint(self, service: str, published_port: int) -> Endpoint:
        """Return where the backend connects: loopback or Compose DNS name."""
        if self.service_network == "host":
            return Endpoint(LOOPBACK_ADDRESS, published_port)
        return Endpoint(service, CONTAINER_PORTS[service])

    @property
    def postgres_endpoint(self) -> Endpoint:
        """PostgreSQL address for the backend."""
        return self._endpoint("postgres", self.postgres_port)

    @property
    def redis_endpoint(self) -> Endpoint:
        """Redis address for the backend."""
        return self._endpoint("redis", self.redis_port)

    @property
    def mongodb_endpoint(self) -> Endpoint:
        """MongoDB address for the backend."""
        return self._endpoint("mongodb", self.mongo_port)

    @property
    def qdrant_endpoint(self) -> Endpoint:
        """Qdrant HTTP address for the backend."""
        return self._endpoint("qdrant", self.qdrant_http_port)

    @property
    def rustfs_endpoint(self) -> Endpoint:
        """RustFS S3 API address for the backend."""
        return self._endpoint("rustfs", self.rustfs_api_port)

    @property
    def neo4j_endpoint(self) -> Endpoint:
        """Neo4j Bolt address for the backend."""
        return self._endpoint("neo4j", self.neo4j_bolt_port)

    @property
    def opensearch_endpoint(self) -> Endpoint:
        """OpenSearch HTTP address for the backend."""
        return self._endpoint("opensearch", self.opensearch_port)

    @property
    def postgres_url(self) -> str:
        """PostgreSQL URL (backend connection, superuser)."""
        endpoint = self.postgres_endpoint
        return (
            f"postgresql://{quote(self.postgres_user, safe='')}"
            f":{quote(self.postgres_password.get_secret_value(), safe='')}"
            f"@{endpoint.address}/{quote(self.postgres_db, safe='')}"
        )

    @property
    def mongo_url(self) -> str:
        """MongoDB URL (backend connection)."""
        return (
            f"mongodb://{quote(self.mongo_user, safe='')}"
            f":{quote(self.mongo_password.get_secret_value(), safe='')}"
            f"@{self.mongodb_endpoint.address}"
        )

    # --- SQLAlchemy URLs (never built with string interpolation) -------------

    def _db_url(self, user: str, password: SecretStr, database: str) -> URL:
        endpoint = self.postgres_endpoint
        return URL.create(
            ASYNC_PG_DRIVER,
            username=user,
            password=password.get_secret_value(),
            host=endpoint.host,
            port=endpoint.port,
            database=database,
        )

    @property
    def app_db_url(self) -> URL:
        """Infra Hub database URL for the least-privilege application role."""
        return self._db_url(
            self.infra_hub_db_app_user,
            self.infra_hub_db_app_password,
            self.infra_hub_db_name,
        )

    @property
    def migrator_password(self) -> SecretStr:
        """The migrator role password; raises if it is not configured."""
        return self.require(
            self.infra_hub_db_migrator_password, "INFRA_HUB_DB_MIGRATOR_PASSWORD"
        )

    @property
    def initial_admin_secret(self) -> SecretStr:
        """The initial admin password; raises if it is not configured."""
        return self.require(self.initial_admin_password, "INITIAL_ADMIN_PASSWORD")

    @staticmethod
    def require(value: SecretStr | None, name: str) -> SecretStr:
        """Return a configured secret or raise a value-free error naming it."""
        if value is None:
            raise MissingSettingError(f"{name} is required for this command")
        return value

    @property
    def migrator_db_url(self) -> URL:
        """Infra Hub database URL for the schema-owning migrator role."""
        return self._db_url(
            self.infra_hub_db_migrator_user,
            self.migrator_password,
            self.infra_hub_db_name,
        )

    def bootstrap_db_url(self, database: str | None = None) -> URL:
        """Superuser URL used only for provisioning (defaults to POSTGRES_DB)."""
        return self._db_url(
            self.postgres_user, self.postgres_password, database or self.postgres_db
        )

    # --- user-facing URLs (always public host + published port) -------------

    def _public(self, port: int, path: str = "") -> str:
        return f"http://{self.service_public_host}:{port}{path}"

    @property
    def postgres_admin_url(self) -> str:
        """pgAdmin URL used by the dashboard."""
        return self._public(self.pgadmin_port)

    @property
    def redis_admin_url(self) -> str:
        """RedisInsight URL used by the dashboard."""
        return self._public(self.redisinsight_port)

    @property
    def mongodb_admin_url(self) -> str:
        """Mongo Express URL used by the dashboard."""
        return self._public(self.mongo_express_port)

    @property
    def qdrant_admin_url(self) -> str:
        """Qdrant dashboard URL used by the dashboard."""
        return self._public(self.qdrant_http_port, "/dashboard")

    @property
    def rustfs_admin_url(self) -> str:
        """RustFS console URL used by the dashboard."""
        return self._public(self.rustfs_console_port, "/rustfs/console/")

    @property
    def neo4j_admin_url(self) -> str:
        """Neo4j Browser URL used by the dashboard."""
        return self._public(self.neo4j_http_port)

    @property
    def neo4j_bolt_uri(self) -> str:
        """Neo4j Bolt URI shown to users."""
        return f"bolt://{self.service_public_host}:{self.neo4j_bolt_port}"

    @property
    def opensearch_admin_url(self) -> str:
        """OpenSearch Dashboards URL used by the dashboard."""
        return self._public(self.opensearch_dashboards_port)

    @property
    def opensearch_url(self) -> str:
        """OpenSearch HTTP endpoint shown to users."""
        return self._public(self.opensearch_port)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
