"""Durable run registry and resuming a swarm run from saved state."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from autonoma import runs_store
from autonoma.event_bus import bus
from autonoma.models import AgentPersona, FileArtifact, ProjectState, Task, TaskStatus


def _project() -> ProjectState:
    p = ProjectState(name="demo", description="build a demo")
    p.agents = [
        AgentPersona(name="Director", role="director"),
        AgentPersona(name="Coder", emoji="🔧", role="coder", skills=["python"], color="cyan"),
        AgentPersona(name="Tester", emoji="🧪", role="tester", skills=["pytest"], color="green"),
    ]
    p.tasks = [
        Task(title="done one", description="", status=TaskStatus.DONE, assigned_to="Coder"),
        Task(
            title="mid-flight", description="", status=TaskStatus.IN_PROGRESS, assigned_to="Coder"
        ),
        Task(title="claimed", description="", status=TaskStatus.ASSIGNED, assigned_to="Tester"),
        Task(title="in review", description="", status=TaskStatus.REVIEW, assigned_to="Tester"),
        Task(title="untouched", description="", status=TaskStatus.OPEN),
    ]
    p.files = [FileArtifact(path="main.py", content="print('hi')\n", created_by="Coder")]
    return p


# ── registry ──────────────────────────────────────────────────────────


async def _new_run(**kw: Any) -> str:
    defaults: dict[str, Any] = dict(
        owner_user_id="alice",
        goal="build a demo",
        project_name="demo",
        max_rounds=10,
        preset_id=None,
        overrides=None,
        session_id=1,
    )
    run_id = await runs_store.create_run(**{**defaults, **kw})
    assert run_id
    return run_id


async def test_running_rows_become_interrupted_on_startup(fresh_db: Path) -> None:
    live = await _new_run()
    closed = await _new_run()
    await runs_store.save_progress(live, 4, _project().to_json())
    await runs_store.finish_run(closed, "finished", round_number=9, state_json=_project().to_json())

    assert await runs_store.mark_interrupted_on_startup() == 1
    assert await runs_store.mark_interrupted_on_startup() == 0  # idempotent

    rec = await runs_store.get_run(live)
    assert rec is not None and rec.status == "interrupted" and rec.resumable
    assert rec.round_number == 4
    assert ProjectState.from_json(rec.state_json).files[0].path == "main.py"
    done = await runs_store.get_run(closed)
    assert done is not None and done.status == "finished" and not done.resumable


async def test_listing_is_scoped_to_the_owner(fresh_db: Path) -> None:
    mine = await _new_run(owner_user_id="alice")
    theirs = await _new_run(owner_user_id="bob")
    ownerless = await _new_run(owner_user_id=None)
    for rid in (mine, theirs, ownerless):
        await runs_store.finish_run(rid, "stopped", round_number=2, state_json=_project().to_json())
    still_running = await _new_run(owner_user_id="alice")

    alice = await runs_store.list_runs(owner_user_id="alice")
    assert [r.run_id for r in alice] == [mine]
    assert await runs_store.list_runs(owner_user_id=None) == []
    everyone = await runs_store.list_runs(owner_user_id="root", include_all_owners=True)
    assert {r.run_id for r in everyone} == {mine, theirs, ownerless}
    assert still_running not in {r.run_id for r in everyone}


async def test_summary_counts_and_hides_state(fresh_db: Path) -> None:
    rid = await _new_run(overrides={"budget": {"tokens_per_run": 5}})
    await runs_store.finish_run(rid, "failed", round_number=3, state_json=_project().to_json())
    rec = await runs_store.get_run(rid)
    assert rec is not None and rec.overrides == {"budget": {"tokens_per_run": 5}}
    s = rec.summary()
    assert (s["tasks_done"], s["tasks_total"], s["files"], s["round"]) == (1, 5, 1, 3)
    assert s["resumable"] is True and "state_json" not in s

    finished = _project()
    finished.completed = True
    await runs_store.finish_run(rid, "stopped", state_json=finished.to_json())
    rec = await runs_store.get_run(rid)
    assert rec is not None and rec.summary()["resumable"] is False


async def test_finish_run_rejects_unknown_status(fresh_db: Path) -> None:
    rid = await _new_run()
    with pytest.raises(ValueError):
        await runs_store.finish_run(rid, "running")


# ── AgentSwarm.restore ────────────────────────────────────────────────


async def test_restore_respawns_roster_and_requeues_inflight_tasks(fresh_db: Path) -> None:
    from autonoma.agents.swarm import AgentSwarm
    from autonoma.llm import LLMConfig

    events: list[tuple[str, dict[str, Any]]] = []

    async def tap(event: str, data: dict[str, Any]) -> None:
        events.append((event, data))

    bus.tap(tap)
    swarm = AgentSwarm(llm_config=LLMConfig(provider="anthropic", api_key="x", model="m"))
    project = _project()
    summary = await swarm.restore(project, round_number=7)
    await asyncio.sleep(0)

    assert {"Coder", "Tester"} <= set(swarm.agents)
    assert swarm.agents["Coder"].persona.skills == ["python"]
    by_title = {t.title: t for t in project.tasks}
    assert by_title["mid-flight"].status == TaskStatus.OPEN
    assert by_title["mid-flight"].assigned_to is None
    assert by_title["claimed"].status == TaskStatus.OPEN
    assert by_title["done one"].status == TaskStatus.DONE
    assert by_title["in review"].status == TaskStatus.REVIEW
    assert by_title["in review"].assigned_to == "Tester"
    assert summary == {
        "from_round": 7,
        "tasks_total": 5,
        "tasks_done": 1,
        "tasks_requeued": 2,
        "files": 1,
    }
    assert swarm._round == 7
    names = [e for e, _ in events]
    assert names.count("agent.spawned") == 2
    assert "swarm.resumed" in names and "swarm.ready" in names
    # The Director appears once even though the saved roster listed it.
    assert sum(1 for a in project.agents if a.name == "Director") == 1


# ── authorisation of the resume command ───────────────────────────────


async def test_load_resumable_run_enforces_ownership(fresh_db: Path) -> None:
    from autonoma import api

    rid = await _new_run(owner_user_id="alice")
    await runs_store.finish_run(rid, "interrupted", round_number=2, state_json=_project().to_json())
    ownerless = await _new_run(owner_user_id=None)
    await runs_store.finish_run(
        ownerless, "stopped", round_number=1, state_json=_project().to_json()
    )

    def sess(user: str | None, admin: bool = False) -> Any:
        return SimpleNamespace(owner_user_id=user, is_admin=admin)

    rec, err = await api._load_resumable_run(rid, sess("alice"))
    assert rec is not None and err == ""
    rec, err = await api._load_resumable_run(rid, sess("bob"))
    assert rec is None and err == "No resumable run with that id."
    rec, err = await api._load_resumable_run("f" * 32, sess("alice"))
    assert rec is None and err == "No resumable run with that id."
    # An anonymous session must not match an ownerless run via None == None.
    rec, _ = await api._load_resumable_run(ownerless, sess(None))
    assert rec is None
    rec, _ = await api._load_resumable_run(ownerless, sess(None, admin=True))
    assert rec is not None
    rec, err = await api._load_resumable_run("", sess("alice"))
    assert rec is None and err == "run_id is required"

    await runs_store.finish_run(rid, "superseded")
    rec, err = await api._load_resumable_run(rid, sess("alice"))
    assert rec is None and "superseded" in err


# ── end to end: stop a run, resume it in a new "process" ───────────────


@pytest.fixture
def stub_swarm(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Make ``_run_swarm`` build swarms whose agents use the dry-run stub LLM."""
    from autonoma.agents import swarm as swarm_mod
    from autonoma.config import settings
    from autonoma.eval.stub import stub_factory

    class StubbedSwarm(swarm_mod.AgentSwarm):
        def __init__(self, *a: Any, **kw: Any) -> None:
            super().__init__(*a, **kw)
            self.director._client = stub_factory("Director")

        def spawn_agent(self, *a: Any, **kw: Any) -> Any:
            agent = super().spawn_agent(*a, **kw)
            if agent is not None:
                agent._client = stub_factory(agent.name)
            return agent

    monkeypatch.setattr(swarm_mod, "AgentSwarm", StubbedSwarm)
    monkeypatch.setattr(settings, "output_dir", tmp_path / "output")
    monkeypatch.setattr(settings, "trace_dir", tmp_path / "traces")
    monkeypatch.setattr(settings, "gesture_gen_enabled", False)
    monkeypatch.setattr(settings, "managed_dreams_enabled", False)


async def _run(session_id: int, max_rounds: int, resume: Any = None) -> Any:
    from autonoma import api
    from autonoma._api_headless import _HeadlessWebSocket
    from autonoma.context import current_session_id
    from autonoma.llm import LLMConfig

    cfg = LLMConfig(
        provider="anthropic",
        api_key="dry",
        model="claude-sonnet-5-5",
        worker_model="claude-haiku-5-5",
    )
    session = api.SessionState(ws=_HeadlessWebSocket(), session_id=session_id)  # type: ignore[arg-type]
    session.owner_user_id = "alice"
    session.room_id = session_id
    api._sessions[session_id] = session
    token = current_session_id.set(session_id)
    try:
        await api._run_swarm(
            session_id,
            "A Python CLI that prints FizzBuzz",
            max_rounds,
            llm_config=cfg,
            resume=resume,
        )
    finally:
        current_session_id.reset(token)
        api._sessions.pop(session_id, None)
    return session


async def test_stopped_run_resumes_from_its_saved_round(fresh_db: Path, stub_swarm: None) -> None:
    # Leg 1: only two rounds allowed, so the run ends with work left.
    first = await _run(session_id=9001, max_rounds=2)
    assert first.run_id
    rec = await runs_store.get_run(first.run_id)
    assert rec is not None
    assert rec.status == "stopped" and rec.round_number == 2 and rec.resumable
    saved = ProjectState.from_json(rec.state_json)
    assert saved.tasks and not saved.completed
    files_before = {f.path for f in saved.files}

    # A restart would sweep it too; here it is already resumable.
    listed = await runs_store.list_runs(owner_user_id="alice")
    assert [r.run_id for r in listed] == [first.run_id]

    # Leg 2: a different session (as after a restart) continues it.
    rounds: list[int] = []

    async def on_round(**data: Any) -> None:
        rounds.append(int(data["round"]))

    resumed: list[dict[str, Any]] = []

    async def on_resumed(**data: Any) -> None:
        resumed.append(data)

    bus.on("swarm.round", on_round)
    bus.on("swarm.resumed", on_resumed)
    second = await _run(session_id=9002, max_rounds=8, resume=rec)

    assert resumed and resumed[0]["from_round"] == 2
    assert rounds and rounds[0] == 3, "the round counter continues, it does not restart"
    assert second.run_id and second.run_id != first.run_id

    old = await runs_store.get_run(first.run_id)
    assert old is not None and old.status == "superseded" and not old.resumable
    new = await runs_store.get_run(second.run_id)
    assert new is not None and new.resumed_from == first.run_id
    assert new.round_number > 2
    final = ProjectState.from_json(new.state_json)
    assert files_before <= {f.path for f in final.files}, "files from the first leg are kept"
    done_before = sum(1 for t in saved.tasks if t.status == TaskStatus.DONE)
    assert sum(1 for t in final.tasks if t.status == TaskStatus.DONE) >= done_before
    still_listed = {r.run_id for r in await runs_store.list_runs(owner_user_id="alice")}
    assert first.run_id not in still_listed, "a resumed run is not offered again"
