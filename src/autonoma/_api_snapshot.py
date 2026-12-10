"""Swarm state snapshots sent to a browser on connect, join and reset.

Extracted from ``autonoma.api`` and re-exported there.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from autonoma._api_persist import (  # noqa: F401 — re-exported
    _insert_file_history,
    _record_run_summary,
    _upsert_checkpoint,
)
from autonoma._api_state import _sessions

logger = logging.getLogger(__name__)


# ── Swarm State Snapshot ──────────────────────────────────────────────────

# Per-session snapshot coalescing: tracks in-flight snapshot tasks so
# rapid get_snapshot requests don't pile up. Only one snapshot computes
# at a time per session; subsequent requests reuse the same future.
_snapshot_tasks: dict[int, asyncio.Task[dict[str, Any]]] = {}


async def _get_snapshot_coalesced(session_id: int) -> dict[str, Any]:
    """Return snapshot, coalescing concurrent requests into one computation."""
    existing = _snapshot_tasks.get(session_id)
    if existing is not None and not existing.done():
        return await existing

    async def _compute() -> dict[str, Any]:
        try:
            return await asyncio.get_event_loop().run_in_executor(None, _get_snapshot, session_id)
        finally:
            _snapshot_tasks.pop(session_id, None)

    task = asyncio.create_task(_compute())
    _snapshot_tasks[session_id] = task
    return await task


def _get_snapshot(session_id: int | None) -> dict[str, Any]:
    """Build the current swarm snapshot for a single session."""
    try:
        session = _sessions.get(session_id) if session_id is not None else None
        if session is None or session.swarm is None or session.project is None:
            return {"status": "idle"}

        swarm = session.swarm
        project = session.project

        agents = []
        for name, agent in swarm.agents.items():
            agent_data: dict[str, Any] = {
                "name": name,
                "emoji": agent.persona.emoji,
                "role": agent.persona.role,
                "color": agent.persona.color,
                "position": {"x": agent.position.x, "y": agent.position.y},
                "state": agent.state.value,
                "mood": agent.mood.value if hasattr(agent, "mood") else "focused",
                "level": agent.stats.level if hasattr(agent, "stats") else 1,
                "xp": agent.stats.xp if hasattr(agent, "stats") else 0,
                "xp_to_next": agent.stats.xp_to_next_level if hasattr(agent, "stats") else 50,
            }
            if hasattr(agent, "bones") and agent.bones:
                evolved_sp, evolved_ej = agent.bones.get_evolved_form(
                    agent.stats.level if hasattr(agent, "stats") else 1
                )
                agent_data["species"] = evolved_sp
                agent_data["species_emoji"] = evolved_ej
                agent_data["rarity"] = agent.bones.rarity
                agent_data["catchphrase"] = agent.bones.catchphrase
                agent_data["traits"] = [t.value for t in agent.bones.traits]
                agent_data["stats"] = agent.bones.stats
            if hasattr(agent, "speech") and agent.speech:
                agent_data["speech"] = agent.speech.text
            agents.append(agent_data)

        tasks = [
            {
                "id": t.id,
                "title": t.title,
                "status": t.status.value,
                "assigned_to": t.assigned_to or "",
            }
            for t in project.tasks
        ]

        relationships = []
        if hasattr(swarm, "relationships"):
            for (a, b), rel in swarm.relationships._graph.items():
                if rel.familiarity > 0:
                    relationships.append(
                        {
                            "from": a,
                            "to": b,
                            "trust": rel.trust,
                        }
                    )

        status = "finished" if (not swarm._running and project.final_answer) else "running"

        boss_data: dict[str, Any] | None = None
        if hasattr(swarm, "boss_arena") and swarm.boss_arena.current_boss:
            b = swarm.boss_arena.current_boss
            if b.phase.value in ("appearing", "fighting"):
                boss_data = {
                    "name": b.name,
                    "species": b.species,
                    "level": b.level,
                    "hp": b.hp,
                    "max_hp": b.max_hp,
                    "x": 52.0,
                    "y": 54.0,
                }

        cookies: list[dict[str, Any]] = []
        if hasattr(swarm, "fortune_jar"):
            for name, cookie in swarm.fortune_jar.active_fortunes.items():
                cookies.append(
                    {
                        "recipient": name,
                        "fortune": cookie.fortune,
                        "bonus_xp": cookie.bonus_xp,
                    }
                )

        return {
            "status": status,
            "project_name": project.name,
            "goal": project.description,
            "round": swarm._round,
            "agents": agents,
            "tasks": tasks,
            "files": [
                {
                    "path": f.path,
                    "size": len(f.content),
                    "description": f.description,
                    "created_by": f.created_by,
                }
                for f in project.files
            ],
            "sky": swarm.world_clock.sky_line if hasattr(swarm, "world_clock") else "",
            "relationships": relationships,
            "final_answer": project.final_answer,
            "boss": boss_data,
            "cookies": cookies,
        }
    except Exception as e:
        logger.warning(f"[WS] snapshot failed: {e}")
        return {"status": "idle"}
