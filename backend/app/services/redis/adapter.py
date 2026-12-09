"""
Redis service implementation.
"""

import asyncio
import logging
from typing import Any

import redis.asyncio as redis
from pydantic import JsonValue
from redis.exceptions import ResponseError

from app.config import settings
from app.errors import ServiceInputError
from app.serialization import decode_bytes, to_json_safe
from app.services.redis.schemas import (
    RedisConnection,
    RedisInfo,
    RedisMemory,
    RedisQueryResponse,
)

from ..admin_access import admin_access_block
from ..base import BaseService
from .policy import check_command

logger = logging.getLogger(__name__)

MAX_ITEMS = 1000


def convert_result(value: Any, depth: int = 0) -> JsonValue:
    """Recursively convert a raw Redis reply (bytes, lists, dicts, sets...)."""
    if depth > 16:
        return "...[truncated]"
    if isinstance(value, bytes | bytearray):
        return decode_bytes(bytes(value))
    if isinstance(value, dict):
        return {
            str(convert_key(key)): convert_result(item, depth + 1)
            for key, item in list(value.items())[:MAX_ITEMS]
        }
    if isinstance(value, list | tuple | set | frozenset):
        return [convert_result(item, depth + 1) for item in list(value)[:MAX_ITEMS]]
    return to_json_safe(value, depth)


def convert_key(key: Any) -> str:
    if isinstance(key, bytes | bytearray):
        converted = decode_bytes(bytes(key))
        return converted if isinstance(converted, str) else str(converted)
    return str(key)


class RedisService(BaseService):
    """Redis cache service."""

    name = settings.redis_service_name
    display_name = settings.redis_display_name
    container_name = settings.redis_container_name
    admin_url = settings.redis_admin_url
    admin_container = settings.redisinsight_container_name

    @property
    def connection_url(self) -> str:
        return f"redis://{settings.service_public_host}:{settings.redis_port}"

    def __init__(self) -> None:
        self._client: redis.Redis | None = None

    def _get_client(self) -> redis.Redis:
        """One long-lived client with a small connection pool."""
        if self._client is None:
            timeout = settings.service_request_timeout_seconds
            self._client = redis.Redis(
                host=settings.redis_endpoint.host,
                port=settings.redis_endpoint.port,
                password=settings.redis_password.get_secret_value(),
                decode_responses=False,
                socket_connect_timeout=timeout,
                socket_timeout=timeout,
                max_connections=5,
                health_check_interval=30,
            )
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    async def get_info(self) -> RedisInfo:
        """Memory, keys, clients and version."""
        async with self.upstream():
            client = self._get_client()
            mem = await client.info("memory")
            clients_info = await client.info("clients")
            server_info = await client.info("server")
            db_size = await client.dbsize()
        return RedisInfo(
            status=await asyncio.to_thread(self.get_status),
            admin_access=admin_access_block(
                url=settings.redis_admin_url,
                instructions=[
                    "Open RedisInsight and add a connection to host redis, port 6379 inside Docker.",
                    "Host apps use redis:// on the host-mapped port with REDIS_PASSWORD from the root .env.",  # pragma: allowlist secret
                ],
                login={"password_env": "REDIS_PASSWORD"},  # pragma: allowlist secret
            ),
            connection=RedisConnection(
                url=self.connection_url,
                host=settings.service_public_host,
                port=settings.redis_port,
            ),
            memory=RedisMemory(
                used=mem.get("used_memory_human"),
                peak=mem.get("used_memory_peak_human"),
            ),
            total_keys=int(db_size),
            connected_clients=int(clients_info.get("connected_clients", 0)),
            blocked_clients=int(clients_info.get("blocked_clients", 0)),
            redis_version=str(server_info.get("redis_version", "unknown")),
            uptime_seconds=int(server_info.get("uptime_in_seconds", 0)),
        )

    async def overview_metric(self) -> tuple[str, int]:
        async with self.upstream(3.0):
            return "keys", int(await self._get_client().dbsize())

    async def query(
        self, command: str, args: list[str | int | float], confirm: bool
    ) -> RedisQueryResponse:
        """Execute one Redis command (blocking/destructive ones are policed)."""
        check_command(command, args, confirm)
        words = command.split()
        async with self.upstream():
            try:
                result = await self._raw_command(*words, *args)
            except ResponseError as exc:
                raise ServiceInputError(f"Redis error: {str(exc)[:200]}") from None
        return RedisQueryResponse(result=convert_result(result))

    async def _raw_command(self, *parts: str | int | float) -> Any:
        """Send one command on a dedicated connection and return the raw reply.

        The connection is never taken from (or returned to) the shared pool and
        is always disconnected afterwards, so connection state changed by a
        console command (SELECT, CLIENT SETNAME, ...) cannot leak into the
        pooled calls the dashboard makes.
        """
        pool = self._get_client().connection_pool
        connection = pool.connection_class(**pool.connection_kwargs)
        try:
            await connection.connect()  # type: ignore[no-untyped-call]
            await connection.send_command(*parts)
            return await connection.read_response()
        finally:
            await connection.disconnect()
