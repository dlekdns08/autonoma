"""The /api/ws event contract stays in step with the code on both sides."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

from autonoma import events

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "gen_event_types", ROOT / "scripts" / "gen_event_types.py"
)
assert spec and spec.loader
gen = importlib.util.module_from_spec(spec)
sys.modules["gen_event_types"] = gen
spec.loader.exec_module(gen)

BUS, DIRECT = gen.scan_emits()


def test_no_duplicates() -> None:
    assert len(set(events.BUS_FORWARDED)) == len(events.BUS_FORWARDED)
    assert len(set(events.DIRECT_EVENTS)) == len(events.DIRECT_EVENTS)
    # ``world.event`` is both emitted on the bus and sent directly by the
    # endpoint (spectator-triggered events); nothing else should be.
    assert set(events.BUS_FORWARDED) & set(events.DIRECT_EVENTS) == {"world.event"}


def test_every_forwarded_event_is_emitted_somewhere() -> None:
    dead = set(events.BUS_FORWARDED) - set(BUS) - set(events.DYNAMICALLY_EMITTED)
    assert not dead, f"listed in BUS_FORWARDED but never emitted: {sorted(dead)}"


def test_dynamic_emit_exceptions_are_still_needed() -> None:
    stale = set(events.DYNAMICALLY_EMITTED) & set(BUS)
    assert not stale, f"now statically visible, drop from DYNAMICALLY_EMITTED: {sorted(stale)}"
    assert set(events.DYNAMICALLY_EMITTED) <= set(events.BUS_FORWARDED)


def test_endpoint_sends_only_listed_events() -> None:
    sent = set(DIRECT) | gen._raw_direct_sends()
    unlisted = sent - set(events.DIRECT_EVENTS)
    assert not unlisted, f"sent by the endpoint but not in DIRECT_EVENTS: {sorted(unlisted)}"
    unused = set(events.DIRECT_EVENTS) - sent
    assert not unused, f"in DIRECT_EVENTS but never sent: {sorted(unused)}"


def test_payload_routed_events_carry_a_session_id() -> None:
    for name in events.ROUTE_BY_PAYLOAD_SESSION:
        assert name in events.BUS_FORWARDED
        assert "session_id" in BUS[name].keys, name


def test_generated_files_are_current() -> None:
    assert gen.main(["--check"]) == 0, "run `uv run python scripts/gen_event_types.py`"


# Files whose handlers run on live socket messages. Trace viewers
# (ExecutionTimeline) replay the full bus stream and are not listed.
LIVE_HANDLER_FILES = ("web/src/hooks/useSwarm.ts", "web/src/app/page.tsx")
_COMPARED = re.compile(r'\bevent === "([A-Za-z_.]+)"')
_CASE = re.compile(r'^\s*case "([a-z_]+\.[a-z_.]+)":', re.MULTILINE)


@pytest.mark.parametrize("rel", LIVE_HANDLER_FILES)
def test_frontend_handles_only_events_the_server_sends(rel: str) -> None:
    text = (ROOT / rel).read_text(encoding="utf-8")
    handled = set(_COMPARED.findall(text)) | set(_CASE.findall(text))
    assert handled, f"no handlers found in {rel}; did the matching pattern rot?"
    unknown = handled - set(events.ALL_SERVER_EVENTS)
    assert not unknown, (
        f"{rel} handles events the server never sends: {sorted(unknown)}. "
        "Forward them in autonoma/events.py or delete the handler."
    )


async def test_payload_routed_event_reaches_only_its_room(monkeypatch: pytest.MonkeyPatch) -> None:
    """quest.proposed comes from a REST route (no session ContextVar): it must
    go to the room named in its payload and never to the site-wide broadcast."""
    from autonoma import api

    sent: list[tuple[int, str]] = []
    broadcasts: list[str] = []

    class Sess:
        def __init__(self, sid: int, room: int) -> None:
            self.session_id, self.room_id, self.ws = sid, room, object()

    a, b = Sess(1, 1), Sess(2, 2)
    monkeypatch.setattr(api, "_sessions", {1: a, 2: b})
    monkeypatch.setattr(
        api, "_viewers_in_room", lambda room: [s for s in (a, b) if s.room_id == room]
    )

    async def fake_send(ws: object, message: str) -> bool:
        sent.append((1 if ws is a.ws else 2, message))
        return True

    async def fake_broadcast(event_type: str, data: dict) -> None:  # type: ignore[type-arg]
        broadcasts.append(event_type)

    monkeypatch.setattr(api.manager, "send_message", fake_send)
    monkeypatch.setattr(api.manager, "broadcast", fake_broadcast)

    handler = api._make_handler("quest.proposed")
    await handler(session_id=2, quest_id=7, text="ship it")
    assert [sid for sid, _ in sent] == [2]
    assert '"quest_id": 7' in sent[0][1]

    await handler(session_id=999, quest_id=8, text="nobody home")
    await handler(quest_id=9, text="no session at all")
    assert len(sent) == 1 and broadcasts == []
