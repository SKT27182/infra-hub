"""Request and response models for the redis service."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    Field,
    JsonValue,
    StrictFloat,
    StrictInt,
    model_validator,
)

from app.schemas import InfoBase, Model


class RedisConnection(BaseModel):
    url: str
    host: str
    port: int


class RedisMemory(BaseModel):
    used: str | None
    peak: str | None


class RedisInfo(InfoBase):
    connection: RedisConnection
    memory: RedisMemory
    total_keys: int
    connected_clients: int
    blocked_clients: int
    redis_version: str
    uptime_seconds: int


class RedisInfoResponse(BaseModel):
    name: Literal["redis"]
    info: RedisInfo


RedisArg = Annotated[str | StrictInt | StrictFloat, Field(union_mode="left_to_right")]


class RedisQueryRequest(Model):
    command: str = Field(min_length=1, max_length=128, pattern=r"^\S+( \S+)*$")
    args: list[RedisArg] = Field(default_factory=list, max_length=1000)
    confirm: bool = False

    @model_validator(mode="after")
    def _arg_sizes(self) -> RedisQueryRequest:
        for arg in self.args:
            if len(str(arg).encode("utf-8")) > 64 * 1024:
                raise ValueError("each argument must be at most 64 KiB")
        return self


class RedisQueryResponse(BaseModel):
    result: JsonValue
