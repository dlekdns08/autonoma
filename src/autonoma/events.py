"""The server → browser event contract for ``/api/ws``.

One place names every event a browser can receive. Two kinds:

* ``BUS_FORWARDED`` — emitted on the in-process bus (``bus.emit``) and
  bridged to the WebSocket by ``autonoma.api``. An event that is emitted
  but not listed here never leaves the process.
* ``DIRECT_EVENTS`` — sent by the WebSocket endpoint itself in reply to
  a command or a connection change.

``scripts/gen_event_types.py`` turns this module into
``web/src/lib/generated/events.ts`` (a ``ServerEventName`` union the
frontend's message handler is typed with) and ``docs/events.md`` (the
catalogue, with the payload keys found at each emit site).
``tests/test_event_contract.py`` keeps the three in step with the code:
it fails when the endpoint sends an unlisted name, when a listed bus
event is never emitted, when the generated files are stale, and when
the frontend handles a name the server cannot send.

That last check is how this list came to exist. The frontend had
handlers for eleven events — sandbox runs, Director plan failures and
stall escalations, agent messages, achievements — that were emitted on
the bus and never forwarded, so the toasts and counters behind them had
never fired.
"""

from __future__ import annotations

BUS_FORWARDED: tuple[str, ...] = (
    "swarm.initializing",
    "swarm.ready",
    "swarm.started",
    "swarm.round",
    "swarm.finished",
    "session.metadata",
    "session.checkpoint",
    "agent.speech",
    "agent.speech_token",
    "agent.speech_audio_start",
    "agent.speech_audio_chunk",
    "agent.speech_audio_end",
    "agent.speech_audio_dropped",
    "agent.emote",
    "agent.state",
    "agent.mood",
    "agent.spawned",
    "agent.spawn_failed",
    "agent.error",
    # 2026-10: refusals, delegated-session tool calls, and deep-work
    # lifecycle (see agents/base.py, agents/deepwork.py).
    "agent.refusal",
    "agent.tool_use",
    "agent.progress",
    "agent.compacted",
    "deepwork.started",
    "deepwork.finished",
    "deepwork.cancelled",
    "deepwork.subagent_started",
    "deepwork.subagent_finished",
    "director.intervention",
    "swarm.cost",
    "dream.started",
    "dream.finished",
    "managed.webhook",
    "gesture.generated",
    "gesture.retired",
    "agent.level_up",
    "agent.dream",
    "file.created",
    "task.assigned",
    "task.started",
    "task.completed",
    "help.requested",
    "review.started",
    "director.plan_ready",
    "project.completed",
    "world.event",
    "world.clock",
    "guild.formed",
    "campfire.complete",
    "fortune.given",
    "fortune.fulfilled",
    "fortune.pickup",
    "boss.appeared",
    "boss.defeated",
    "boss.damage",
    "boss.escaped",
    "ghost.appears",
    "quest.expired",
    "relationship.update",
    "letter.sent",
    "trade.completed",
    "quest.completed",
    "quest.assigned",
    "human.feedback",
    "swarm.diagnostic",
    # (``viewer.chat`` / ``room.viewers`` are sent by the endpoint and
    # listed under DIRECT_EVENTS; ``viewer.cheer`` was never emitted.)
    # Spectator → Director advisory hints. Fanned out so every viewer
    # sees other viewers' submissions land (read-only — only the Director
    # reads the buffered text into its prompt; the broadcast is purely
    # presentational).
    "director.hint",
    # Debate Arena (Feature 20)
    "debate.started",
    "debate.resolved",
    # Mocap — global character binding changes (broadcast site-wide).
    "mocap.bindings.updated",
    # Mocap — admin-fired manual trigger. Viewers listen and briefly
    # play the bound clip on top of the normal mood/state/emote chain.
    "mocap.trigger.fired",
    # Mocap — clip library mutations (create/rename/delete). Broadcast
    # site-wide so other clients can invalidate their client-side
    # ``clipCache`` before the 5-minute TTL expires.
    "mocap.clips.updated",
    # Voice — global character voice-binding changes (broadcast site-wide).
    "voice.bindings.updated",
    # Live viewer reactions (one-tap emoji bursts). Broadcast to every
    # viewer in the originating room so the floating-emoji animation
    # plays for everyone, not just the sender.
    "live.reaction",
    # Multi-character podcast (Wave C). Same broadcast model as the
    # swarm's agent.speech_audio_* events — the /podcast page subscribes
    # to these to render captions + drive playback.
    "podcast.started",
    "podcast.line_started",
    "podcast.line_audio_start",
    "podcast.line_audio_chunk",
    "podcast.line_audio_end",
    "podcast.line_failed",
    "podcast.user_input",
    "podcast.paused",
    "podcast.resumed",
    "podcast.ended",
    # ── Handled by the frontend but missing from this list until
    # 2026-12 (see the module docstring). All are emitted inside a swarm
    # task, so they route to the emitting session's room.
    "sandbox.run_started",
    "sandbox.run_finished",
    "director.plan_failed",
    "director.stall_escalated",
    "director.review_auto_approved",
    "message.sent",
    "workspace.complete",
    "achievement.earned",
    "achievement.tier_complete",
    # Quest lifecycle. ``quest.proposed`` comes from a REST route, so it
    # is routed by its payload (``ROUTE_BY_PAYLOAD_SESSION``).
    "quest.proposed",
    "quest.activated",
    # A run continued from saved state (``AgentSwarm.restore``).
    "swarm.resumed",
)

# Sent by the endpoint itself (``manager.send_to_ws`` / ``ws.send_text``).
DIRECT_EVENTS: tuple[str, ...] = (
    "auth.status",
    "auth.required",
    "auth.success",
    "auth.failed",
    "snapshot",
    "error",
    "pong",
    "room.joined",
    "room.join_failed",
    "room.viewers",
    "viewer.chat",
    "viewer_overlay",
    "chat.message",
    "director.hint_rejected",
    "swarm.starting",
    "swarm.stopped",
    "swarm.reset",
    "swarm.error",
    "world.event",
)

# Bus events emitted outside a swarm task (no session ContextVar) that
# belong to one session: delivered to the room of ``payload["session_id"]``
# instead of being broadcast to every connection on the server.
ROUTE_BY_PAYLOAD_SESSION: frozenset[str] = frozenset({"quest.proposed", "quest.activated"})

# Bus events forwarded but emitted through a computed name, which the
# static scan in the tests cannot see. Name → where it is emitted.
DYNAMICALLY_EMITTED: dict[str, str] = {
    "deepwork.subagent_started": 'agents/base.py (f"deepwork.subagent_{phase}")',
    "deepwork.subagent_finished": 'agents/base.py (f"deepwork.subagent_{phase}")',
}

ALL_SERVER_EVENTS: tuple[str, ...] = tuple(dict.fromkeys(BUS_FORWARDED + DIRECT_EVENTS))
