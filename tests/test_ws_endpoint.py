"""Smoke test of ``/api/ws``: connection handshake and command dispatch.

Drives the real endpoint through the per-connection outbox, without
credentials, so it needs no LLM.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient


def _recv_until(ws: Any, event: str, limit: int = 10) -> dict[str, Any]:
    seen = []
    for _ in range(limit):
        msg = json.loads(ws.receive_text())
        seen.append(msg["event"])
        if msg["event"] == event:
            return msg["data"]
    raise AssertionError(f"{event!r} not received; got {seen}")


def test_handshake_ping_and_unauthenticated_commands(fresh_db: Path) -> None:
    from autonoma.api import _sessions, app

    before = set(_sessions)
    with TestClient(app).websocket_connect("/api/ws") as ws:
        status = _recv_until(ws, "auth.status")
        assert status["requires_auth"] is True
        snapshot = _recv_until(ws, "snapshot")
        assert isinstance(snapshot, dict)
        assert len(set(_sessions) - before) == 1

        ws.send_text(json.dumps({"command": "ping"}))
        assert _recv_until(ws, "pong") == {}

        # Starting or resuming a run needs credentials first.
        ws.send_text(json.dumps({"command": "start", "goal": "anything"}))
        assert "message" in _recv_until(ws, "auth.required")
        ws.send_text(json.dumps({"command": "resume", "run_id": "f" * 32}))
        assert "message" in _recv_until(ws, "auth.required")

    # Disconnect cleans the session up.
    assert set(_sessions) == before
