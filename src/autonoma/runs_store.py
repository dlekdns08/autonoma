"""Durable registry of swarm runs (table ``swarm_runs``).

A run's row is written when it starts, updated as rounds complete and
closed with a final status. That is what makes a run resumable after
the process that was executing it is gone:

* ``running`` rows found at startup belong to a previous process and
  are flipped to ``interrupted`` (``mark_interrupted_on_startup``).
* ``interrupted``, ``stopped`` and ``failed`` runs whose project is not
  complete can be started again from their last saved state.

Every function degrades to a logged warning on a database error: losing
the ability to resume must never take a live run down with it.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, insert, select, update

from autonoma.db.engine import get_engine, init_db
from autonoma.db.schema import swarm_runs

logger = logging.getLogger(__name__)

RESUMABLE_STATUSES = ("interrupted", "stopped", "failed")
# ``superseded``: a later run was started from this one.
FINAL_STATUSES = ("finished", "stopped", "failed", "interrupted", "superseded")


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    owner_user_id: str | None
    goal: str
    project_name: str
    max_rounds: int
    preset_id: str | None
    overrides: dict[str, Any] | None
    status: str
    round_number: int
    state_json: str
    resumed_from: str | None
    short_code: str
    created_at: datetime | None
    updated_at: datetime | None

    @property
    def resumable(self) -> bool:
        return self.status in RESUMABLE_STATUSES and bool(self.state_json)

    def summary(self) -> dict[str, Any]:
        """Listing shape for the API: no project state, counts only."""
        done = total = files = 0
        completed = False
        if self.state_json:
            try:
                state = json.loads(self.state_json)
                tasks = state.get("tasks") or []
                total = len(tasks)
                done = sum(1 for t in tasks if t.get("status") == "done")
                files = len({f.get("path") for f in state.get("files") or []})
                completed = bool(state.get("completed"))
            except (ValueError, AttributeError, TypeError):
                logger.warning("[runs] unreadable state for run %s", self.run_id)
        return {
            "run_id": self.run_id,
            "goal": self.goal,
            "status": self.status,
            "round": self.round_number,
            "max_rounds": self.max_rounds,
            "tasks_done": done,
            "tasks_total": total,
            "files": files,
            "completed": completed,
            "resumable": self.resumable and not completed,
            "resumed_from": self.resumed_from,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


def _record(row: Any) -> RunRecord:
    overrides: dict[str, Any] | None = None
    if row.overrides_json:
        try:
            loaded = json.loads(row.overrides_json)
            overrides = loaded if isinstance(loaded, dict) else None
        except ValueError:
            overrides = None
    return RunRecord(
        run_id=row.run_id,
        owner_user_id=row.owner_user_id,
        goal=row.goal,
        project_name=row.project_name,
        max_rounds=int(row.max_rounds),
        preset_id=row.preset_id,
        overrides=overrides,
        status=row.status,
        round_number=int(row.round_number),
        state_json=row.state_json or "",
        resumed_from=row.resumed_from,
        short_code=row.short_code or "",
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def create_run(
    *,
    owner_user_id: str | None,
    goal: str,
    project_name: str,
    max_rounds: int,
    preset_id: str | None,
    overrides: dict[str, Any] | None,
    session_id: int,
    short_code: str = "",
    resumed_from: str | None = None,
    round_number: int = 0,
    state_json: str = "",
) -> str | None:
    """Insert a ``running`` row and return its id (None if the DB refused)."""
    run_id = uuid.uuid4().hex
    try:
        await init_db()
        async with get_engine().begin() as conn:
            await conn.execute(
                insert(swarm_runs).values(
                    run_id=run_id,
                    owner_user_id=owner_user_id,
                    goal=goal,
                    project_name=project_name,
                    max_rounds=int(max_rounds),
                    preset_id=preset_id if isinstance(preset_id, str) else None,
                    overrides_json=json.dumps(overrides) if overrides else None,
                    status="running",
                    round_number=int(round_number),
                    state_json=state_json,
                    resumed_from=resumed_from,
                    short_code=short_code,
                    session_id=int(session_id),
                )
            )
    except Exception as exc:
        logger.warning("[runs] could not register run (resume unavailable for it): %s", exc)
        return None
    return run_id


async def save_progress(run_id: str | None, round_number: int, state_json: str) -> bool:
    """Store the latest project state for a run that is still going."""
    if not run_id:
        return False
    try:
        async with get_engine().begin() as conn:
            await conn.execute(
                update(swarm_runs)
                .where(swarm_runs.c.run_id == run_id)
                .values(
                    round_number=int(round_number),
                    state_json=state_json,
                    updated_at=func.current_timestamp(),
                )
            )
        return True
    except Exception as exc:
        logger.warning("[runs] progress save failed for %s: %s", run_id, exc)
        return False


async def finish_run(
    run_id: str | None,
    status: str,
    *,
    round_number: int | None = None,
    state_json: str | None = None,
) -> None:
    """Close a run with its final status (and final state, when given)."""
    if not run_id:
        return
    if status not in FINAL_STATUSES:
        raise ValueError(f"not a final run status: {status!r}")
    values: dict[str, Any] = {"status": status, "updated_at": func.current_timestamp()}
    if round_number is not None:
        values["round_number"] = int(round_number)
    if state_json is not None:
        values["state_json"] = state_json
    try:
        async with get_engine().begin() as conn:
            await conn.execute(
                update(swarm_runs).where(swarm_runs.c.run_id == run_id).values(**values)
            )
    except Exception as exc:
        logger.warning("[runs] could not close run %s as %s: %s", run_id, status, exc)


async def mark_interrupted_on_startup() -> int:
    """Flip ``running`` rows to ``interrupted``. Call once, before serving.

    Nothing is running yet when the process starts, so any row still
    marked ``running`` was left behind by a process that died.
    """
    try:
        await init_db()
        async with get_engine().begin() as conn:
            result = await conn.execute(
                update(swarm_runs)
                .where(swarm_runs.c.status == "running")
                .values(status="interrupted", updated_at=func.current_timestamp())
            )
            count = int(result.rowcount or 0)
    except Exception as exc:
        logger.warning("[runs] could not sweep interrupted runs: %s", exc)
        return 0
    if count:
        logger.warning("[runs] %d run(s) were interrupted by the last shutdown", count)
    return count


async def get_run(run_id: str) -> RunRecord | None:
    try:
        async with get_engine().connect() as conn:
            row = (
                await conn.execute(select(swarm_runs).where(swarm_runs.c.run_id == run_id))
            ).first()
    except Exception as exc:
        logger.warning("[runs] lookup failed for %s: %s", run_id, exc)
        return None
    return _record(row) if row is not None else None


async def list_runs(
    *,
    owner_user_id: str | None,
    include_all_owners: bool = False,
    resumable_only: bool = True,
    limit: int = 20,
) -> list[RunRecord]:
    """Most recently updated first. Non-admins only ever see their own runs."""
    stmt = select(swarm_runs).order_by(swarm_runs.c.updated_at.desc(), swarm_runs.c.run_id)
    if not include_all_owners:
        if owner_user_id is None:
            return []
        stmt = stmt.where(swarm_runs.c.owner_user_id == owner_user_id)
    if resumable_only:
        stmt = stmt.where(swarm_runs.c.status.in_(RESUMABLE_STATUSES))
    try:
        await init_db()
        async with get_engine().connect() as conn:
            rows = (await conn.execute(stmt.limit(max(1, min(int(limit), 200))))).fetchall()
    except Exception as exc:
        logger.warning("[runs] listing failed: %s", exc)
        return []
    return [_record(r) for r in rows]
