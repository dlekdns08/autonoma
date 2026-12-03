"""Per-connection session and room state for the WebSocket API.

Extracted from ``autonoma.api``; the names are re-exported there, and the
dicts are shared objects, so ``autonoma.api._sessions`` and
``autonoma._api_state._sessions`` are the same registry.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import time
from dataclasses import dataclass
from typing import Any

from fastapi import (
    WebSocket,
)

from autonoma._api_persist import (  # noqa: F401 — re-exported
    _insert_file_history,
    _record_run_summary,
    _upsert_checkpoint,
)
from autonoma.llm import LLMConfig

logger = logging.getLogger(__name__)


# ── Per-session state ────────────────────────────────────────────────────
# Each WebSocket connection owns its own swarm/project/task so that
# concurrent users don't share state or see each other's events.
# The session id we hand out to clients is the integer id of the
# WebSocket object; it is unique for the lifetime of the connection.


@dataclass
class SessionState:
    """A single WebSocket subscriber.

    A session is a *viewer*. The actual swarm state — the agents, the
    map, the project — lives on the ``RoomState`` referenced by
    ``room_id``. ``llm_config`` is per-viewer because providers/keys are
    a viewer-level concern (each viewer may bring their own).

    The ``swarm`` / ``project`` / ``task`` attributes are read-through
    properties that proxy to the session's room when one exists.
    """

    ws: WebSocket
    session_id: int
    llm_config: LLMConfig | None = None
    # True when this WS authenticated via the admin password path (or
    # an admin cookie, once wired). Governs which harness policy
    # knobs the session is allowed to flip at start time — see
    # ``_resolve_start_policy``'s ``is_admin`` parameter.
    is_admin: bool = False
    # Defaults to a "private room of one" with id == session_id; updated
    # when the session creates a real room (via ``start``) or joins one
    # via short code. Always non-None so handlers can rely on it.
    room_id: int = 0
    # Display name for chat. Defaults to a friendly anonymous handle until
    # the viewer sets one via the ``set_name`` command.
    display_name: str = ""
    # Set when this session authenticates via HTTP cookie. File/artifact
    # endpoints check this to reject cross-user access. None means either
    # a legacy admin-password session or a user-provided-API-key session
    # (both only expose the owner's own session_id to their browser).
    owner_user_id: str | None = None
    # ``swarm_runs.run_id`` of the run this session is executing (or last
    # executed). None until a run starts, or when the registry write failed.
    run_id: str | None = None
    # Per-connection brute-force guard for the legacy admin-password
    # auth path. Locks the connection out after too many failures within
    # the window so a hostile client can't enumerate passwords on a
    # single WS.
    failed_auth_attempts: int = 0
    last_failed_auth_at: float = 0.0
    # Same shape but for ``join_room`` short-code probes — without this
    # an attacker can enumerate live rooms by spamming codes on a
    # single WS. Same per-connection scope as the admin guard above.
    failed_join_attempts: int = 0
    last_failed_join_at: float = 0.0
    # Last-fired-at timestamp for the viewer chat-command bridge
    # (``!cheer`` / ``!cookie`` / ``!boo``). Tracked here so the throttle
    # is per-WS — viewers can't dodge it by reconnecting unless they
    # actually drop their socket, which is the right trade-off for an
    # in-memory MVP guard. Reset to 0.0 implicitly on connect.
    last_viewer_command_at: float = 0.0
    # Last-fired-at timestamp for the director-hint command. Separate
    # window from chat commands because hints reach an LLM prompt and
    # warrant a slower cadence (see ``_DIRECTOR_HINT_THROTTLE_SECONDS``).
    last_director_hint_at: float = 0.0

    # ── Compatibility shims (read-through to the room) ──
    @property
    def swarm(self) -> Any:
        room = _rooms.get(self.room_id)
        return room.swarm if room else None

    @swarm.setter
    def swarm(self, value: Any) -> None:
        room = _rooms.get(self.room_id)
        if room is not None:
            room.swarm = value

    @property
    def project(self) -> Any:
        room = _rooms.get(self.room_id)
        return room.project if room else None

    @project.setter
    def project(self, value: Any) -> None:
        room = _rooms.get(self.room_id)
        if room is not None:
            room.project = value

    @property
    def task(self) -> asyncio.Task | None:
        room = _rooms.get(self.room_id)
        return room.task if room else None

    @task.setter
    def task(self, value: asyncio.Task | None) -> None:
        room = _rooms.get(self.room_id)
        if room is not None:
            room.task = value


@dataclass
class RoomState:
    """A live swarm scene shared by one or more viewers (sessions).

    A room is created when a session calls ``start``. The creator is the
    *owner* — only they can stop / reset the run. Other viewers join via
    short code; they can chat and watch but can't drive the swarm.

    The room id mirrors the owner's session id for the room's lifetime.
    Reusing the int avoids a parallel id space and means existing
    bus-routing code continues to work unchanged.
    """

    room_id: int
    owner_session_id: int
    short_code: str
    swarm: Any = None
    project: Any = None
    task: asyncio.Task | None = None
    # ── live-share fields (2026-05) ────────────────────────────────────
    # Off by default. Hosts opt-in via POST /api/live-share/visibility,
    # which sets ``is_public=True`` and announces the room on the
    # ``/live`` directory page. Title and description are operator-set
    # so the directory card can advertise more than the goal text.
    is_public: bool = False
    public_title: str = ""
    public_description: str = ""
    started_at: float = 0.0  # time.time() when the room went live


_sessions: dict[int, SessionState] = {}


# Expose ``session_id → owner_user_id`` to modules that can't import
# ``api`` directly (cutscenes, scheduler). Registered once at module
# load; the resolver closes over the live ``_sessions`` dict so it
# always sees current state.
def _resolve_session_owner(session_id: int) -> str | None:
    sess = _sessions.get(session_id)
    return sess.owner_user_id if sess is not None else None


# ── Headless WebSocket stub ──────────────────────────────────────────
#
# Cron-triggered runs and other backend-only swarm spawns don't have a
# browser on the other end. ``_run_swarm`` is heavily coupled to the
# WebSocket-backed ``SessionState`` though, so the cheapest way to
# reuse the existing run loop (with checkpoints, run-summary writes,
# observability bookkeeping intact) is to feed it a stub that
# satisfies the WebSocket protocol but drops every outbound message.
#
# IMPORTANT: this is a *write-only* sink. Any inbound-receive code that
# tries to await ``receive_text`` on it will hang forever — but the
# headless launcher never goes near the inbound loop, so that path is
# never exercised.

# Headless runner symbols (``_HeadlessWebSocket``, ``_next_headless_session_id``,
# ``_run_swarm_headless``, ``_on_schedule_fire_requested``) live in
# ``autonoma._api_headless`` — re-exported below near where they're used.
_rooms: dict[int, RoomState] = {}


# Lookup by short code (uppercase A-Z + 2-9 — no I/O/0/1 to avoid
# misreads when someone reads it aloud).
_short_codes: dict[str, int] = {}


# Guards mutations to ``_rooms`` and ``_short_codes``. Room
# creation/destruction interleaves with HTTP handlers that read these
# maps, and the disconnect-cleanup path touches both: without the lock a
# concurrent ``_create_room`` and a viewer disconnect can both update
# ``_short_codes`` and leave a stale code pointing at a torn-down room
# id (observed once in dev as a 404 on a freshly issued code).
_rooms_lock: asyncio.Lock | None = None


def _get_rooms_lock() -> asyncio.Lock:
    """Lazy singleton — see ``_TASKS_LOCK_SINGLETON`` in agents.base for
    the same pattern. Keeps the module importable before the event loop
    exists (tests, CLI commands)."""
    global _rooms_lock
    if _rooms_lock is None:
        _rooms_lock = asyncio.Lock()
    return _rooms_lock


# Monotonic session-id source. ``id(ws)`` was the previous source and
# could alias across connections once the WebSocket object was GC'd and
# its memory slot reused, letting a fresh connection inherit a stale
# session's room/file state. ``itertools.count`` is atomic in CPython and
# the counter survives for the lifetime of the process.
_next_session_id: itertools.count[int] = itertools.count(1)


def _generate_short_code() -> str:
    """Generate a 6-char alphanumeric short code unique among live rooms.

    Avoids 0/1/I/O so a viewer reading the code aloud doesn't get
    misheard. Falls through with secrets.choice (cryptographic RNG) so
    the codes can't be guessed from a sequence.
    """
    import secrets

    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    for _ in range(20):
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if code not in _short_codes:
            return code
    # Vanishingly unlikely under normal load — but if it ever fires we
    # want to know rather than spin forever.
    raise RuntimeError("could not allocate a unique short code")


async def _create_room_for(session: SessionState, preferred_code: str = "") -> RoomState:
    """Create a new room owned by ``session`` and reroute the session
    into it. Returns the room (also stored in ``_rooms``).

    ``preferred_code`` is used as the short code when it is free: a
    resumed run asks for the code it had before, so share links handed
    out before a restart keep working.

    Holds ``_get_rooms_lock()`` across the short-code allocation and the
    two-map insert so a concurrent disconnect cleanup can't race with the
    room becoming visible — see the comment on ``_rooms_lock``.
    """
    async with _get_rooms_lock():
        code = (
            preferred_code
            if preferred_code and preferred_code not in _short_codes
            else _generate_short_code()
        )
        room = RoomState(
            room_id=session.session_id,
            owner_session_id=session.session_id,
            short_code=code,
            started_at=time.time(),
        )
        _rooms[room.room_id] = room
        _short_codes[code] = room.room_id
        session.room_id = room.room_id
        return room


def _viewers_in_room(room_id: int) -> list[SessionState]:
    """Return every live session currently bound to ``room_id``.

    Iteration over ``_sessions.values()`` happens without a lock — in
    CPython the dict iteration is safe (no segfault on concurrent
    mutation) but the resulting list may include sessions that were
    removed mid-iteration or miss ones that joined mid-iteration. Both
    outcomes are acceptable for our use cases: callers either
    broadcast (a missed viewer just gets the next event) or count for
    UX (a one-frame stale count is invisible). Adding a lock here was
    measured to introduce contention on the hot bus-event path with
    no observable benefit; the snapshot is taken to a list so the
    iteration is bounded.
    """
    # ``list(...)`` snapshots the dict view so subsequent iteration in
    # callers can't observe later mutations of ``_sessions``.
    return [s for s in list(_sessions.values()) if s.room_id == room_id]
