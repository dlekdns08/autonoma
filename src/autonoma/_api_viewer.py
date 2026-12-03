"""Spectator input guardrails: rate limits, director hints and viewer chat commands.

Extracted from ``autonoma.api`` and re-exported there.
"""

from __future__ import annotations

import logging
import time

from autonoma._api_persist import (  # noqa: F401 — re-exported
    _insert_file_history,
    _record_run_summary,
    _upsert_checkpoint,
)
from autonoma._api_state import _rooms
from autonoma.context import current_session_id as _current_session_id
from autonoma.event_bus import bus

logger = logging.getLogger(__name__)


# Legacy admin-password brute-force guardrails. Per-connection (not per
# IP) because that's the scope we can enforce from inside the WS loop;
# hostile clients opening many WS connections are a separate concern
# that belongs on the reverse proxy.
_ADMIN_AUTH_MAX_ATTEMPTS = 5


_ADMIN_AUTH_WINDOW_SECONDS = 60.0


# Room-code probe guardrails. 6-character short codes are 34^6 ≈ 1.5 B
# combinations so brute-force is infeasible, but a determined probe
# could still enumerate every live room over time. Match the admin
# auth limits — 5 failures per minute per WS — to keep the surface
# area uniform.
_JOIN_ROOM_MAX_ATTEMPTS = 5


_JOIN_ROOM_WINDOW_SECONDS = 60.0


# Chat-command bridge (``!cheer`` / ``!cookie`` / ``!boo``) — per-viewer
# throttle so a single spectator can't spam reactions and drown out the
# swarm. 4 seconds is short enough to feel responsive (one command per
# typing cadence) and long enough that an inadvertent double-send drops
# the second copy. Keyed on session id, which is stable for the lifetime
# of a WS connection.
_VIEWER_COMMAND_THROTTLE_SECONDS = 4.0


_VIEWER_COMMAND_ICONS: dict[str, str] = {
    "cheer": "✨",
    "cookie": "🍪",
    "boo": "👎",
}


# ── Director-hint guardrails ─────────────────────────────────────────────
# Viewers can post short suggestions that surface in the Director's next
# situation report. The text reaches an LLM prompt, so the sanitizer has
# to be conservative: cap length, kill control chars, and defang JSON /
# prompt-delimiter tokens that would otherwise let a hostile viewer
# break out of the "viewer suggestions" section into the system harness.
# 10 seconds per viewer keeps a single spectator from drowning the
# situation report on their own — a busy room of 10 viewers can still
# push ~60 hints/min into the buffer (the deque drops the oldest).
_DIRECTOR_HINT_MAX_CHARS = 140


_DIRECTOR_HINT_THROTTLE_SECONDS = 10.0


_DIRECTOR_HINT_BUFFER_SIZE = 5


def _sanitize_director_hint(raw: str) -> str:
    """Defang a viewer-submitted hint before it reaches the Director's prompt.

    Rules (in order):
      1. Trim, drop empties.
      2. Strip ASCII control chars (keep regular text + spaces).
      3. Collapse internal whitespace runs to a single space so a viewer
         can't smuggle a multi-line prompt past a single-line UI.
      4. Replace ``{`` / ``}`` with ``(`` / ``)`` so the hint can't close
         the JSON/dict syntax the harness prompt uses to frame examples.
      5. Replace ``==`` runs with ``= =`` so a hint can't forge a new
         ``== SECTION ==`` header inside the situation report.
      6. Clamp to ``_DIRECTOR_HINT_MAX_CHARS``.

    Returns "" when the hint is empty after sanitization — the caller
    treats that as a silent no-op (the throttle counter is left alone so
    accidentally pressing send on a blank input doesn't lock the viewer
    out for 10s).
    """
    if not raw:
        return ""
    cleaned = raw.strip()
    if not cleaned:
        return ""
    # 2: map ASCII whitespace (newlines, tabs, CR, FF, VT) to a plain
    # space FIRST so the next step preserves word boundaries when the
    # control char dies. Without this, ``"foo\nbar"`` collapses into
    # ``"foobar"``, which is uglier and slightly easier to weaponise
    # (smuggling adjacent tokens through a single-line UI).
    cleaned = "".join(" " if ch in "\n\r\t\v\f" else ch for ch in cleaned)
    # 3: drop the remaining non-printable / control chars, then collapse
    # whitespace runs to a single space.
    cleaned = "".join(ch for ch in cleaned if ch.isprintable() or ch == " ")
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return ""
    # 4 + 5: defang section delimiters.
    cleaned = cleaned.replace("{", "(").replace("}", ")")
    while "==" in cleaned:
        cleaned = cleaned.replace("==", "= =")
    return cleaned[:_DIRECTOR_HINT_MAX_CHARS]


async def _handle_viewer_command(
    text: str,
    *,
    session_id: int,
    room_id: int,
    last_command_at: float,
    now: float | None = None,
) -> tuple[bool, float]:
    """Parse and dispatch a ``!verb target`` chat-command bridge line.

    Pure-ish helper extracted from the WS chat handler so the parser /
    throttle / emit fan-out can be unit-tested without driving a full
    WebSocket lifecycle. Returns ``(emitted, new_last_command_at)``:

    * ``emitted`` is True only when an ``agent.emote`` actually fired
      (known verb, known agent in the room's live swarm, and the
      throttle window has elapsed since the previous successful
      command).
    * ``new_last_command_at`` is the timestamp the caller should write
      back to ``session.last_viewer_command_at``; unchanged when nothing
      emitted, set to ``now`` when an emit went through.

    Unknown verbs / missing target / no live swarm / unknown agent
    name are all silently no-ops (the chat fan-out already broadcast
    the raw text as ``viewer.chat`` upstream).
    """
    if not text or not text.startswith("!"):
        return False, last_command_at
    body = text[1:].strip()
    parts = body.split(maxsplit=1)
    verb = parts[0].lower() if parts else ""
    target_name = parts[1].strip() if len(parts) > 1 else ""
    icon = _VIEWER_COMMAND_ICONS.get(verb)
    if icon is None or not target_name:
        return False, last_command_at

    room = _rooms.get(room_id)
    swarm = room.swarm if room is not None else None
    if swarm is None:
        return False, last_command_at
    try:
        agents_map = swarm.agents
    except AttributeError:
        return False, last_command_at
    if target_name not in agents_map:
        return False, last_command_at

    fire_at = time.time() if now is None else now
    if (fire_at - last_command_at) < _VIEWER_COMMAND_THROTTLE_SECONDS:
        # Throttled — chat line still surfaced upstream, but no emote.
        return False, last_command_at

    token = _current_session_id.set(session_id)
    try:
        await bus.emit(
            "agent.emote",
            agent=target_name,
            icon=icon,
            ttl_ms=2500,
        )
    finally:
        _current_session_id.reset(token)
    return True, fire_at
