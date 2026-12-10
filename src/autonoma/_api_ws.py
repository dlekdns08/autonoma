"""WebSocket connection manager and event serialization helpers.

Extracted from ``autonoma.api`` to keep the main module focused on
routing / lifespan / handlers. The symbols are re-exported from
``autonoma.api`` so existing import paths continue to work.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from typing import Any

from fastapi import WebSocket

from autonoma.config import settings
from autonoma.observability_otel import prom_registry

logger = logging.getLogger(__name__)


class _Outbox:
    """One connection's bounded send queue and the task draining it."""

    __slots__ = ("queue", "task", "dropped")

    def __init__(self, maxsize: int) -> None:
        self.queue: asyncio.Queue[str] = asyncio.Queue(maxsize=maxsize)
        self.task: asyncio.Task[None] | None = None
        self.dropped = False


class ConnectionManager:
    """Tracks live WebSocket connections and provides routed delivery.

    Every registered connection owns a bounded outbox drained by its own
    writer task, so emitting an event never waits on a client's socket:
    ``bus.emit`` awaits its handlers, and a viewer whose TCP buffer is
    full used to stall the agent loop for everyone in the room. A client
    that falls ``ws_send_queue_max`` messages behind, or whose socket
    takes longer than ``ws_send_timeout_seconds`` to accept one message,
    is disconnected (close code 1013); it reconnects and resyncs from a
    fresh snapshot instead of replaying a stream with holes in it.

    Events are never fanned out to all connections anymore — each event
    belongs to a single session and is sent only to that session's ws.
    ``broadcast`` is kept for the rare system-wide message but should be
    used sparingly now that swarms are per-session.
    """

    def __init__(self) -> None:
        self.connections: list[WebSocket] = []
        self._outboxes: dict[int, _Outbox] = {}
        # Strong references to in-flight close tasks (asyncio only keeps
        # weak ones, so an unreferenced task can be collected mid-flight).
        self._closing: set[asyncio.Task[None]] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.connections.append(ws)
        box = _Outbox(max(1, settings.ws_send_queue_max))
        box.task = asyncio.create_task(self._drain(ws, box), name="ws-outbox")
        self._outboxes[id(ws)] = box
        logger.info(f"[WS] Client connected ({len(self.connections)} total)")

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self.connections:
            self.connections.remove(ws)
        box = self._outboxes.pop(id(ws), None)
        if box is not None and box.task is not None:
            box.task.cancel()
        logger.info(f"[WS] Client disconnected ({len(self.connections)} total)")

    async def _drain(self, ws: WebSocket, box: _Outbox) -> None:
        timeout = settings.ws_send_timeout_seconds
        while True:
            message = await box.queue.get()
            try:
                await asyncio.wait_for(ws.send_text(message), timeout if timeout > 0 else None)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # timeout, closed socket, transport error
                reason = "send_timeout" if isinstance(exc, TimeoutError) else "send_failed"
                self._drop(ws, box, reason, detail=repr(exc))
                return

    def _drop(self, ws: WebSocket, box: _Outbox, reason: str, *, detail: str = "") -> None:
        """Stop delivering to ``ws`` and close it without waiting on it."""
        if box.dropped:
            return
        box.dropped = True
        prom_registry.inc("autonoma_ws_clients_dropped_total", {"reason": reason})
        logger.warning("[ws] dropping client (%s, %d queued) %s", reason, box.queue.qsize(), detail)
        if ws in self.connections:
            self.connections.remove(ws)
        # The outbox stays registered (marked dropped) until the endpoint
        # calls ``disconnect``, so later sends to this socket return False
        # instead of falling through to the direct-write path.
        current = asyncio.current_task()
        if box.task is not None and box.task is not current:
            box.task.cancel()
        task = asyncio.create_task(self._close(ws), name="ws-close")
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    @staticmethod
    async def _close(ws: WebSocket) -> None:
        # 1013 "try again later": the client's reconnect logic resyncs.
        # Bounded, because the peer that made us drop it is by
        # definition not reading.
        with contextlib.suppress(Exception):
            await asyncio.wait_for(ws.close(code=1013), 2.0)

    async def send_message(self, ws: WebSocket, message: str) -> bool:
        """Queue an already-serialized message for ``ws``.

        Returns False when the client was (or just got) dropped. Does not
        wait on the socket for a registered connection. A websocket that
        never went through ``connect`` has no outbox and is written to
        directly, still under the send timeout.
        """
        box = self._outboxes.get(id(ws))
        if box is None:
            timeout = settings.ws_send_timeout_seconds
            try:
                await asyncio.wait_for(ws.send_text(message), timeout if timeout > 0 else None)
                return True
            except Exception:
                logger.exception("[ws] direct send failed")
                return False
        if box.dropped:
            return False
        try:
            box.queue.put_nowait(message)
        except asyncio.QueueFull:
            self._drop(ws, box, "queue_full")
            return False
        return True

    async def send_to_ws(self, ws: WebSocket, event_type: str, data: dict[str, Any]) -> bool:
        """Send a single event to one websocket. Returns False on failure."""
        return await self.send_message(ws, _make_event_message(event_type, data))

    async def flush(self, ws: WebSocket, timeout: float = 2.0) -> None:
        """Wait (bounded) until everything queued for ``ws`` has been handed to the socket."""
        box = self._outboxes.get(id(ws))
        if box is None:
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not box.queue.empty() and not box.dropped and loop.time() < deadline:
            await asyncio.sleep(0.005)

    async def broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        """Fan out an event to every live connection (system-wide only)."""
        message = _make_event_message(event_type, data)
        # Snapshot the connection list — a drop mutates it.
        for ws in list(self.connections):
            await self.send_message(ws, message)


manager = ConnectionManager()


def _serialize(obj: Any) -> Any:
    """Make event data JSON-serializable."""
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_serialize(item) for item in obj]
    if hasattr(obj, "value"):  # Enum
        return obj.value
    if hasattr(obj, "__dataclass_fields__"):  # dataclass
        return {k: _serialize(getattr(obj, k)) for k in obj.__dataclass_fields__}
    return obj


def _make_event_message(event_type: str, data: dict[str, Any]) -> str:
    """Serialize an event to a JSON string ready to send over WebSocket."""
    return json.dumps({"event": event_type, "data": _serialize(data)})
