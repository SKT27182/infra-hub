"""Adapter unit tests with fake drivers (no live services needed)."""

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from app.errors import ServiceInputError, UpstreamError
from app.services.neo4j import Neo4jService
from app.services.neo4j.schemas import Neo4jCypherParams


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self.consumed = False

    def keys(self) -> list[str]:
        return list(self._rows[0]) if self._rows else []

    def __aiter__(self) -> _FakeResult:
        self._iter = iter(self._rows)
        return self

    async def __anext__(self) -> Any:
        try:
            row = next(self._iter)
        except StopIteration:
            raise StopAsyncIteration from None
        return SimpleNamespace(data=lambda: row)

    async def consume(self) -> None:
        self.consumed = True


class _FakeTx:
    def __init__(self, result: _FakeResult, error: BaseException | None = None) -> None:
        self.result = result
        self.error = error
        self.committed = False
        self.rolled_back = False

    async def run(self, cypher: str, params: dict[str, Any]) -> _FakeResult:
        if self.error:
            raise self.error
        return self.result

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


class _FakeSession:
    def __init__(self, tx: _FakeTx) -> None:
        self.tx = tx
        self.begin_kwargs: dict[str, Any] = {}

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def begin_transaction(self, **kwargs: Any) -> _FakeTx:
        self.begin_kwargs = kwargs
        return self.tx

    async def execute_write(self, *_: Any, **__: Any) -> None:  # pragma: no cover
        raise AssertionError("execute_write auto-retries and must not be used")


def _neo4j(
    monkeypatch: pytest.MonkeyPatch, tx: _FakeTx
) -> tuple[Neo4jService, _FakeSession]:
    session = _FakeSession(tx)
    service = Neo4jService()
    monkeypatch.setattr(
        service, "_get_driver", lambda: SimpleNamespace(session=lambda: session)
    )
    return service, session


@pytest.mark.asyncio
async def test_neo4j_runs_one_explicit_transaction_with_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tx = _FakeTx(_FakeResult([{"n": i} for i in range(5)]))
    service, session = _neo4j(monkeypatch, tx)
    result = await service.run_cypher(Neo4jCypherParams(cypher="RETURN 1", limit=3))
    assert session.begin_kwargs == {"timeout": 10.0}
    assert tx.committed and tx.result.consumed and not tx.rolled_back
    assert result.count == 3 and result.truncated and result.columns == ["n"]


@pytest.mark.asyncio
async def test_neo4j_failures_roll_back_and_never_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from neo4j.exceptions import ClientError, TransientError

    tx = _FakeTx(
        _FakeResult([]), error=ClientError("Neo.ClientError.Statement.SyntaxError: bad")
    )
    service, _ = _neo4j(monkeypatch, tx)
    with pytest.raises(ServiceInputError, match="rejected the query"):
        await service.run_cypher(Neo4jCypherParams(cypher="RETRUN 1"))
    assert tx.rolled_back and not tx.committed
    transient = _FakeTx(
        _FakeResult([]), error=TransientError("Neo.TransientError.X: y")
    )
    service, _ = _neo4j(monkeypatch, transient)
    with pytest.raises(UpstreamError):
        await service.run_cypher(Neo4jCypherParams(cypher="RETURN 1"))
    assert transient.rolled_back


@pytest.mark.asyncio
async def test_neo4j_cancellation_rolls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    tx = _FakeTx(_FakeResult([]), error=asyncio.CancelledError())
    service, _ = _neo4j(monkeypatch, tx)
    with pytest.raises(asyncio.CancelledError):
        await service.run_cypher(Neo4jCypherParams(cypher="RETURN 1"))
    assert tx.rolled_back
