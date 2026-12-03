"""A slow WebSocket client must not stall whoever emits events."""

from __future__ import annotations

import asyncio

import pytest

from autonoma._api_ws import ConnectionManager
from autonoma.config import settings


class FakeWS:
    """Minimal stand-in for a Starlette WebSocket."""

    def __init__(self, *, stall: bool = False) -> None:
        self.sent: list[str] = []
        self.closed_with: int | None = None
        self._gate = asyncio.Event()
        if not stall:
            self._gate.set()

    async def accept(self) -> None:
        return None

    async def send_text(self, message: str) -> None:
        await self._gate.wait()
        self.sent.append(message)

    async def close(self, code: int = 1000) -> None:
        self.closed_with = code


@pytest.fixture
def small_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ws_send_queue_max", 3)
    monkeypatch.setattr(settings, "ws_send_timeout_seconds", 0.05)


async def test_messages_arrive_in_order() -> None:
    mgr = ConnectionManager()
    ws = FakeWS()
    await mgr.connect(ws)  # type: ignore[arg-type]
    for i in range(20):
        assert await mgr.send_to_ws(ws, "n", {"i": i})  # type: ignore[arg-type]
    await mgr.flush(ws)  # type: ignore[arg-type]
    await asyncio.sleep(0)
    assert [m for m in ws.sent] == [f'{{"event": "n", "data": {{"i": {i}}}}}' for i in range(20)]
    mgr.disconnect(ws)  # type: ignore[arg-type]


async def test_stalled_client_does_not_block_sender(small_queue: None) -> None:
    mgr = ConnectionManager()
    slow, fast = FakeWS(stall=True), FakeWS()
    await mgr.connect(slow)  # type: ignore[arg-type]
    await mgr.connect(fast)  # type: ignore[arg-type]

    async def emit_many() -> list[bool]:
        results = []
        for i in range(10):
            results.append(await mgr.send_message(slow, f"m{i}"))  # type: ignore[arg-type]
            await mgr.send_message(fast, f"m{i}")  # type: ignore[arg-type]
            # A real emitter awaits between events (LLM calls, DB writes);
            # the queue bound is about lag, not about one synchronous burst.
            await asyncio.sleep(0)
        return results

    # Would hang forever if sends awaited the stalled socket.
    results = await asyncio.wait_for(emit_many(), 1.0)
    assert results[0] is True
    assert results[-1] is False  # overflowed → dropped

    await mgr.flush(fast)  # type: ignore[arg-type]
    await asyncio.sleep(0.01)
    assert fast.sent == [f"m{i}" for i in range(10)]
    assert slow.closed_with == 1013
    assert slow not in mgr.connections
    # Still refused after the drop, and never written to directly.
    assert await mgr.send_message(slow, "late") is False  # type: ignore[arg-type]
    assert slow.sent == []


async def test_send_timeout_drops_client(small_queue: None) -> None:
    mgr = ConnectionManager()
    slow = FakeWS(stall=True)
    await mgr.connect(slow)  # type: ignore[arg-type]
    assert await mgr.send_message(slow, "one")  # type: ignore[arg-type]
    await asyncio.sleep(0.2)
    assert slow.closed_with == 1013
    assert await mgr.send_message(slow, "two") is False  # type: ignore[arg-type]
    mgr.disconnect(slow)  # type: ignore[arg-type]


async def test_broadcast_skips_dropped_clients(small_queue: None) -> None:
    mgr = ConnectionManager()
    slow, fast = FakeWS(stall=True), FakeWS()
    await mgr.connect(slow)  # type: ignore[arg-type]
    await mgr.connect(fast)  # type: ignore[arg-type]
    for i in range(8):
        await asyncio.wait_for(mgr.broadcast("tick", {"i": i}), 1.0)
        await asyncio.sleep(0)
    await mgr.flush(fast)  # type: ignore[arg-type]
    await asyncio.sleep(0.01)
    assert len(fast.sent) == 8
    assert slow not in mgr.connections
