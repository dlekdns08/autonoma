# Architecture

How a goal typed into the browser becomes agents working on a stage, and
where each piece lives. For the full lists see the generated references:
[`configuration.md`](./configuration.md) (settings) and
[`events.md`](./events.md) (WebSocket events).

## One run, end to end

```
browser ── {"command":"start"} ──▶ /api/ws (api.py)
                                     │ _cmd_start → _run_swarm (one asyncio task per session)
                                     ▼
                              AgentSwarm (agents/swarm.py)
                                │  Director.decompose_goal → tasks + spawn requests
                                │  round loop: every agent observe → decide → act
                                ▼
                         bus.emit("agent.speech", …)        event_bus.py
                                │
              ┌─────────────────┼──────────────────────────┐
              ▼                 ▼                          ▼
      WebSocket bridge     server reactions          tracing tap
      (events.BUS_FORWARDED) (achievements, clips,    (traces/, replay)
              │              cutscenes, anomaly, …)
              ▼
     per-connection outbox (_api_ws.py) ──▶ browser ──▶ reduceSwarmState ──▶ stage
```

1. **Connection.** `/api/ws` accepts a socket, creates a `SessionState`
   (`_api_state.py`) and sends `auth.status` and a `snapshot`. Commands
   arrive as `{"command": ...}` JSON.
2. **Start.** `_run_swarm` builds an `AgentSwarm`, registers the run in
   `swarm_runs`, and runs it as a task whose context carries the session
   id in a `ContextVar` (`context.py`).
3. **Rounds.** The Director plans once, then each round every agent
   takes one action through the LLM (`llm.py`): claim a task, write a
   file, message a peer, run code in the sandbox, ask for help. After
   the actions the world simulation ticks (`agents/swarm_world.py`).
4. **Events.** Everything observable is a `bus.emit(name, **payload)`.
   The bridge in `api.py` forwards the names listed in
   `events.BUS_FORWARDED` to the room of the emitting session, found via
   the `ContextVar`. An event that is not in that list stays inside the
   process.
5. **Delivery.** Each socket has a bounded outbox and its own writer
   task. Emitting never waits on a client; a client that falls too far
   behind is closed with code 1013 and resyncs from a snapshot.
6. **Frontend.** `useSwarm` owns the socket, auth, toasts and voice.
   State transitions are the pure `reduceSwarmState` in
   `web/src/lib/swarmReducer.ts`. Event names are typed by the generated
   `web/src/lib/generated/events.ts`.

## Backend map (`src/autonoma/`)

| Area | Modules | Responsibility |
|---|---|---|
| HTTP/WS surface | `api.py`, `_api_state.py`, `_api_ws.py`, `_api_viewer.py`, `_api_snapshot.py`, `_api_startup.py`, `_api_headless.py`, `_api_persist.py`, `routers/` | App, the `/api/ws` endpoint, session and room registries, outbox, REST routers per feature |
| Contract | `events.py`, `config.py`, `config_meta.py` | Which events reach browsers; settings and their introspection |
| Agents | `agents/base.py`, `agents/director.py`, `agents/swarm.py`, `agents/swarm_world.py`, `agents/actions.py`, `agents/deepwork.py`, `managed/` | The decide/act loop, planning, orchestration, world mechanics, delegated deep work |
| World model | `world/` (facade over `relationships`, `memory`, `achievements`, `social`, `narrative`, `world_events`, `quest_board`, `economy`, `boss`, `post`, `personality`, `environment`, …) | The simulation state the mechanics operate on |
| LLM | `llm.py`, `pricing.py`, `model_catalog.py` | Provider abstraction, cost accounting |
| Execution | `sandbox.py`, `sandbox_runtime.py`, `ci_loop.py`, `workspace/` | Running agent-written code, checking and writing artifacts |
| Persistence | `db/`, `runs_store.py`, `tracing.py` | SQLite schema and migrations, the run registry, traces |
| Observability | `observability_otel.py`, `errors.py`, `billing.py`, `anomaly.py` | Traces and metrics, counted exceptions, billed cost, anomaly rules |
| Evaluation | `eval/`, `harness/` | Fixed-goal suites and gates; policy presets and strategies |
| Media | `tts*.py`, `voice/`, `mocap/`, `gestures/`, `vmc.py` | Speech, lip-sync input, motion |

## State and what survives a restart

| State | Lives in | After a restart |
|---|---|---|
| Characters, achievements, memoirs, personas, voices, mocap clips | SQLite (`data/autonoma.db`) | Kept |
| A run's goal, policy selection, tasks, files, roster, round | `swarm_runs` (saved at each round boundary) | Kept; the run is marked `interrupted` and can be resumed |
| Sessions, rooms, viewers, sockets | Memory (`_api_state.py`) | Gone; clients reconnect |
| Agents' LLM conversation history, relationships, moods, boss/quest state | Memory (on `AgentSwarm`) | Gone; a resumed run re-plans from the task list |
| API keys supplied by users | Memory, per session | Gone; never written to disk |

Consequences worth knowing:

- **One process.** Rooms and sockets are in-process, and events are
  routed by a `ContextVar`. Running several API workers would split
  rooms across processes. Scale up, not out, until that state moves to
  a shared store.
- **Resume is a restart from saved work, not a thaw.** Finished tasks
  and files are kept and the round counter continues; tasks that were
  in flight are requeued because the context that was working on them
  is gone (`AgentSwarm.restore`).

## Conventions that keep the pieces in step

- **Events.** Add the name to `events.py`, run
  `uv run python scripts/gen_event_types.py`, handle it in the frontend.
  `tests/test_event_contract.py` fails if the server, the generated
  types and the frontend handlers disagree.
- **Settings.** Add the field to `config.py` under a section header and
  run `uv run python scripts/gen_config_docs.py`. Unknown `AUTONOMA_*`
  variables are reported at startup.
- **Ignored exceptions.** Never `except ...: pass`. Use
  `autonoma.errors.swallowed` (or `reap` for a cancelled task); both
  feed `autonoma_handled_exceptions_total`.
- **Schema.** Add a numbered migration in `db/engine.py`; startup
  verifies live columns against the metadata.
- **Behaviour changes to the swarm.** Run `make eval-dry` locally; the
  weekly `Eval` workflow measures completion, CI pass rate and cost on
  real models.
