# Autonoma

**Self-organizing agent swarm with a live cast you can watch.**

[한국어 README](./README.ko.md)

```
     ╔═╗╦ ╦╔╦╗╔═╗╔╗╔╔═╗╔╦╗╔═╗
     ╠═╣║ ║ ║ ║ ║║║║║ ║║║║╠═╣
     ╩ ╩╚═╝ ╩ ╚═╝╝╚╝╚═╝╩ ╩╩ ╩
     Self-Organizing Agent Swarm
```

Describe what you want to build. A **Director** agent decomposes the goal,
spawns specialized agents, routes work between them, and celebrates when
everything lands. You watch it all happen — in a terminal dashboard, a
cyber-HUD pixel map, or as 3D VTuber characters with lip-sync, moods, and
gestures driven by the agents' actual behavior.

## Interfaces

| Interface | What it is | When to use |
| --- | --- | --- |
| **Terminal TUI** | Rich-based animated dashboard with ASCII sprites | Local runs, CI, headless demos |
| **Pixel stage** (web) | 2D cyber-HUD room view over WebSocket | Day-to-day browser use |
| **VTuber stage** (web) | 3D VRM spotlight with TTS + lip-sync + VRoid Hub models | Streaming, personality-forward demos |
| **OBS mode** (`/obs`) | Chromakey-friendly clean VTuber feed | Live streaming / compositing |

## Features

- **Autonomous planning** — the Director decomposes goals, assigns tasks, and spawns more agents when the workload demands it.
- **Agents pick their own work** — each agent runs an observe → decide → act loop: `work_on_task`, `create_file`, `send_message`, `request_help`, `spawn_agent`, `complete_task`, `celebrate`.
- **Persistent characters** — SQLite-backed character registry, so recurring agents keep their names, personalities, and levels across sessions.
- **Live VTuber performance** — mood-driven blendshapes, 5-vowel lip-sync, contrapposto weight shift, beat gestures during speech, cross-faded state transitions.
- **Multi-viewer rooms** — host starts a swarm, others join via a short code and watch in sync.
- **Pluggable LLM backend** — Anthropic, OpenAI, or any OpenAI-compatible endpoint (vLLM).
- **Runs survive a restart** — each run's goal, tasks, files, roster and round are saved at every round boundary. After the server restarts, the run shows up in the web UI's resumable-runs panel (labelled 이어할 수 있는 실행) and picks up from its saved tasks and files. Agents re-plan from the task list; their conversation history is not restored.
- **Slow viewers can't stall the room** — every WebSocket connection has its own bounded send queue; a client that falls too far behind is disconnected (close code 1013) and can reconnect, while everyone else keeps receiving events on time.
- **Self-authored gestures (opt-in)** — an LLM choreographer composes each character's signature moves from a procedural motion-family DSL; scores are validated against joint limits and velocity caps, stored as mocap clips, played by the stage, and voted on by viewers.
- **Deep work (opt-in)** — with `AUTONOMA_WORKER_BACKEND=agent_sdk`, a worker that picks up a task delegates the real building to a Claude Agent SDK session in the project workspace; its text and tool calls stream to the stage, and the files it writes become project artifacts.
- **Native tool-use agent protocol** — each action is a strict tool; the Director plans on Sonnet 5.5 while workers decide on Haiku 5.5, with append-only histories, prompt caching, and spectator hints delivered as operator-channel system messages.
- **Optional TTS** — self-hosted OmniVoice zero-shot cloning (MPS/CUDA/CPU) with per-agent voice assignment and budget caps.
- **Sandboxed execution** — agents run code they write under Anthropic's sandbox runtime (`srt`: seatbelt / bubblewrap + proxy network filtering, no container) when installed, else sandbox-exec / bubblewrap, with CPU / wall-time / memory limits. Deep-work sessions run their bash under Claude Code's OS sandbox with a domain allow-list.

### 2026-05 feature pack

A second wave of opt-in features, all behind `AUTONOMA_*_ENABLED` flags
(see [`.env.example`](./.env.example)). Off by default; flip the flag
to enable.

- **Live share & directory** — `/live` lists every public room; `/share/{code}` is the shareable landing page with Open-Graph metadata. Hosts toggle visibility per session.
- **Achievements & memoirs** — XP unlocks persist in `earned_achievements`; long-running characters get periodic LLM-summarised memoirs that compress their journal into the system prompt.
- **Honourable retirement & ghost cameos** — characters who survive `retirement_min_runs` × `retirement_min_level` retire; their compacted memoir lives on as a 5%-per-round dream cameo in future runs.
- **Auto-highlight reel** — server-side detection of clip-worthy moments (boss kills, raid victories, donation spikes); the OBS overlay records the actual MP4 from the buffer.
- **Live quests** — viewers propose / vote on round-objective cards; the winner activates as a swarm-wide buff for one round.
- **Viewer betting** — channel-points style markets; viewers stake 10/50/100 on outcomes, leaderboard tracks lifetime winnings.
- **Multi-viewer cursors + stickers** — spectators see each other's mouse trails on the stage and can fling emoji.
- **Procedural BGM** — Web-Audio synth crossfades between calm/focus/tension layers based on the swarm's mood; one-shot pulses on boss kicks and raid fanfares.
- **Persona breeding** — combine two published persona seeds into a child persona with merged tags and blended `prompt_style`.
- **Goal recommender** — `/api/inspire` reads a GitHub URL or file tree and proposes 5 next-feature goals via the LLM.
- **Sign-language fingerspelling** — Hangul-jamo fallback that turns out-of-vocabulary words into fingerspell pose plans.
- **Voice consent + watermark** — voice profiles require a recorded consent phrase before TTS use; synthesised audio is LSB-watermarked.
- **VMC/OSC bridge** — push live mocap frames to VRChat / VMC4U over OSC UDP. The browser's `/mocap` page becomes a head-tracker for any external 3D receiver.
- **Anomaly detection** — repetition, mood-drift, file-churn, LLM-error-burst rules emit `session.anomaly` events that surface in the A/B compare report.
- **A/B preset comparison** — pick two finished runs (`/admin/ab-compare`), compare tasks-done %, rounds, anomalies, LLM cost.
- **Swarm-vs-swarm coordinator** — invite-based matchmaking + ELO leaderboard. The local instance hosts the coordinator endpoints under `/api/coordinator/*`.
- **MCP server** — built on the official `mcp` SDK; serves the standard streamable-HTTP transport at `/mcp` (plus the legacy `POST /mcp/jsonrpc` endpoint) and exposes `list_sessions`, `start_swarm_headless`, `get_run_status` (call-now / poll-later for long runs), `fetch_run_summary`, `fetch_diary`, `fetch_world_events` as MCP tools so Claude Code / Cursor can drive Autonoma directly. Point a client at `http://<host>:8000/mcp` with an `X-MCP-Token` header equal to `AUTONOMA_COORDINATOR_TOKEN`. Off by default; gated by `AUTONOMA_MCP_SERVER_ENABLED`.
- **Auto CI loop** — every file an agent creates is sandbox-checked (ruff for `.py`, `tsc` for `.ts/.tsx`, `json.loads` for `.json`); failures fold back into the agent's inbox as a fix-task.
- **OpenTelemetry + Prometheus** — `setup_otel()` exports traces to OTLP, including the Claude SDK's own request spans (session id as conversation id); `/metrics` serves Prometheus scrape format. `GET /api/billing/summary` reconciles the list-price `swarm.cost` estimates against Anthropic's billed usage & cost reports.

## Quick start

### Prerequisites

- Python 3.12+, [uv](https://docs.astral.sh/uv/)
- Node.js 20+ (only for the web UI)
- `ANTHROPIC_API_KEY` *or* `OPENAI_API_KEY` *or* a vLLM endpoint

### Terminal TUI only

```bash
uv sync
export ANTHROPIC_API_KEY=sk-ant-...

# Build something
uv run autonoma build "A REST API for managing bookmarks with tags and search"

# Walk-through mode
uv run autonoma interactive

# Canned demo
uv run autonoma demo
```

### Web UI (backend + frontend)

```bash
# Terminal 1 — API + WebSocket server
uv sync
export ANTHROPIC_API_KEY=sk-ant-...
uv run uvicorn autonoma.api:app --port 8000

# Terminal 2 — Next.js frontend
cd web
npm install
npm run dev          # http://localhost:3000
```

Open the web app and paste your project goal. The Director takes it from there.
If the server restarted mid-run, the start screen lists the interrupted run in the
resumable-runs panel (이어할 수 있는 실행); resuming continues from the saved tasks and files.

### Measuring changes (eval harness)

```bash
uv run python -m autonoma.eval --dry-run                       # stub model, no cost: proves the harness
uv run python -m autonoma.eval --suite core \
    --variants baseline,advisor,sonnet-workers --repeats 3 --budget-usd 10
```

Runs fixed goals headlessly per variant (model tiers, advisor, decision protocol, Director interventions, deep work), interleaved so a budget stop leaves a fair comparison, and writes `output/eval/<ts>/report.md`: completion, files that parse/lint, $/run, $/task done, rounds, cache hit rate. `--budget-usd` is a hard cap across the whole eval. `--fail-on-crash`, `--min-ci-pass` and `--min-completion` turn a run into a gate (exit 1), and `--history FILE` appends one JSON line per variant for tracking over time. CI runs the dry run on every push; `.github/workflows/eval.yml` runs a budget-capped live suite weekly and on demand when the `ANTHROPIC_API_KEY` secret is set.

### End-to-end & visual tests

```bash
cd web
npx playwright install chromium   # once
npm run e2e                        # builds the app, mocks the backend
npm run e2e:update                 # re-record baselines after an intended UI change
```

The backend is never started: `web/e2e/support/mockBackend.ts` answers the HTTP API and plays the WebSocket server with a fixed cast, so the VTuber stage renders the same characters every run. Tests cover every route (no uncaught errors), a real VRM render on the OBS green screen (pixel check), and screenshot baselines for the OBS overlay, dashboard, and login. Baselines are per-OS (`*-darwin.png`, `*-linux.png`); CI writes missing Linux ones and uploads them as an artifact to commit.

### Text-to-motion with Kimodo (optional, GPU)

Self-authored gestures can come from a motion-diffusion model instead of the procedural DSL. `scripts/motion_server_kimodo.py` wraps [NVIDIA Kimodo](https://github.com/nv-tlabs/kimodo) (Apache-2.0 code; the `Kimodo-SMPLX-RP-v1` checkpoint is under the NVIDIA R&D Model License) in the motion-server contract: it shells out to `kimodo_gen`, reads the AMASS NPZ and converts SMPL-X axis-angle poses to the SMPL-22 quaternion payload the stage retargets onto VRM bones.

```bash
# on the GPU machine (~17 GB VRAM; Linux; needs access to meta-llama/Meta-Llama-3-8B-Instruct via `hf auth login`)
conda create -n kimodo python=3.10 && conda activate kimodo
pip install torch && pip install git+https://github.com/nv-tlabs/kimodo.git
KIMODO_GEN=$(which kimodo_gen) uv run python scripts/motion_server_kimodo.py --port 8090

# on the Autonoma side
AUTONOMA_GESTURE_MOTION_BACKEND=http
AUTONOMA_GESTURE_MOTION_URL=http://<gpu-host>:8090/generate
```

Generated clips still pass the joint-limit / velocity validator; anything the model gets wrong falls back to the DSL choreographer.

## Architecture

How a run flows through these pieces, what survives a restart, and the
conventions that keep server and frontend in step:
[`docs/architecture.md`](./docs/architecture.md). The WebSocket event
catalogue is [`docs/events.md`](./docs/events.md).

```
src/autonoma/
├── cli.py              # Click CLI — build / interactive / demo
├── api.py              # FastAPI app + /api/ws endpoint (helpers in _api_*.py)
├── events.py           # Which events reach browsers (source of the TS types)
├── runs_store.py       # Durable run registry: resume after a restart
├── config.py           # pydantic-settings config (AUTONOMA_* env vars)
├── event_bus.py        # Async pub/sub with wildcard subscriptions
├── models.py           # Core data models (Persona, Task, Message, ...)
├── world/              # Mood, memory, relationships, quests, boss, ... (one module each)
├── llm.py              # Provider abstraction (Anthropic / OpenAI / vLLM)
├── tts.py, tts_worker.py
├── agents/
│   ├── base.py         # AutonomousAgent — observe→decide→act loop
│   ├── director.py     # Decomposes goals, spawns specialized agents
│   ├── swarm.py        # Lifecycle, round loop, spawning, routing, restore
│   └── swarm_world.py  # World simulation mixin (moods, guilds, boss, quests)
├── tui/                # Rich-based animated dashboard
├── engine/             # Unified swarm + TUI + workspace runner
├── db/                 # SQLite persistent character registry
└── sandbox.py          # Bubblewrap code-execution sandbox

web/src/
├── app/
│   ├── page.tsx                # Main dashboard (pixel + VTuber + chat)
│   ├── obs/                    # Chromakey-friendly VTuber-only feed
│   └── chibi-gallery/          # Procedural chibi face gallery
├── components/
│   ├── Stage.tsx               # 2D pixel cyber-HUD room
│   ├── vtuber/
│   │   ├── VTuberStage.tsx     # 3D spotlight + gallery
│   │   ├── VRMCharacter.tsx    # VRM render + gesture/expression engine
│   │   ├── vrmCatalog.json     # Single source of truth for VRM models
│   │   └── vrmCredits.ts       # Typed API over the catalog
│   └── stage/                  # Backdrops, particles, minimap
└── hooks/
    ├── useSwarm.ts             # WebSocket connection, auth, toasts (state: lib/swarmReducer.ts)
    └── useAgentVoice.ts        # Per-agent TTS playback + lip-sync amplitude
```

## Configuration

Settings are loaded from environment variables (`AUTONOMA_*` prefix) or a
`.env` file next to the process. Every setting, grouped, with its
default: [`docs/configuration.md`](./docs/configuration.md) (generated
from `config.py`). An `AUTONOMA_*` variable that matches no setting is
ignored and named in a startup warning. The most common ones:

| Variable | Purpose | Default |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | Provider credentials (bare names accepted) | — |
| `AUTONOMA_PROVIDER` | `anthropic` / `openai` / `vllm` | `anthropic` |
| `AUTONOMA_MODEL` | Model id | `claude-sonnet-5-5` |
| `AUTONOMA_WORKER_MODEL` | Worker agents' model (empty → `claude-haiku-5-5` on Anthropic) | `claude-haiku-5-5` |
| `AUTONOMA_DIRECTOR_EFFORT` / `AUTONOMA_WORKER_EFFORT` | Thinking depth per tier (`low`…`max`) | `high` / `low` |
| `AUTONOMA_DECISION_PROTOCOL` | `auto` (native tool use; JSON on vLLM), `tool_use`, or `json` | `auto` |
| `AUTONOMA_WORKER_BACKEND` | `native` (one file per round), `agent_sdk` (Claude Code session in `output/<project>/`; `uv sync --extra agent-sdk`), or `managed_agents` (Anthropic-hosted outcome-driven session with a per-character memory store) | `native` |
| `AUTONOMA_SANDBOX_BACKEND` | run_code isolation: `auto` prefers Anthropic's sandbox runtime (`srt`), else sandbox-exec / bwrap / rlimit | `auto` |
| `AUTONOMA_SANDBOX_AUTO_INSTALL` | On startup, install the pinned `srt` into `data/sandbox-runtime/` when it is missing (needs `npm`) | `true` |
| `AUTONOMA_SWARM_BUDGET_USD` | Hard stop at this list-price spend per run (LLM + deep work); `swarm.cost` reports spend and cache hit rate each round | `0` (off) |
| `AUTONOMA_MANAGED_MULTIAGENT` | Hosted deep work as a lead that delegates to copies of itself and a cheap Test runner; sub-threads appear on stage | `false` |
| `AUTONOMA_GESTURE_MOTION_BACKEND` | `http` asks an external text-to-motion server (SMPL-22 → VRM retarget), else the DSL choreographer | `procedural` |
| `AUTONOMA_GESTURE_GEN_ENABLED` | Compose each character's signature gestures with an LLM choreographer (procedural families → validated clip; viewers vote) | `false` |
| `AUTONOMA_ADVISOR_MODEL` | Advisor tool: workers consult this stronger model mid-turn (empty = off) | — |
| `AUTONOMA_DIRECTOR_LLM_INTERVENTIONS` | Director asks the planning model for one directive on stalls | `true` |
| `AUTONOMA_GUEST_MODE` | `open` lets anyone with their own LLM key start a guest session and run swarms on this server; `off` refuses guests | `open` |
| `AUTONOMA_AUTH_RATE_LIMIT_PER_MINUTE` | Login / signup / guest attempts per client IP (login also per username); `0` disables | `10` |
| `AUTONOMA_METRICS_TOKEN` | Bearer token required by `/metrics` in production (unset → 404) | — |
| `AUTONOMA_API_DOCS_ENABLED` | `/docs`, `/redoc`, `/openapi.json`; unset → on in dev, off in production | — |
| `AUTONOMA_ALLOW_PRIVATE_LLM_URLS` | Allow a guest's vLLM `base_url` to target loopback/private addresses; unset → dev only | — |
| `AUTONOMA_OTEL_CONTENT_MODE` | Claude SDK OpenTelemetry spans (`anthropic.messages.create`, GenAI attributes) export through `AUTONOMA_OTEL_ENDPOINT`; `content` also exports prompts/responses | `metadata_only` |
| `AUTONOMA_ANTHROPIC_ADMIN_API_KEY` | Admin API key for `GET /api/billing/summary` — billed USD by day/model and token usage from Anthropic's usage & cost reports (admin only) | — |
| `AUTONOMA_AGENT_COMPACTION` | At the history round cap: `server` summarizes the trail into a signed compaction block (beta) so the agent keeps what it tried; `reset` drops it | `server` |
| `AUTONOMA_TURN_SCOPED_NOTES` | Viewer hints/operator notes apply for one round (`clear_at` beta), then stay cleared in the history | `true` |
| `AUTONOMA_THINKING_UPDATES` | `thinking.display: "updates"` (beta): the model's progress notes become `agent.progress` status lines on stage | `true` |
| `AUTONOMA_MANAGED_DREAMS_ENABLED` | After a run, consolidate each character's hosted sessions into its memory store (`worker_backend=managed_agents`) | `false` |
| `AUTONOMA_VLLM_BASE_URL` / `AUTONOMA_VLLM_API_KEY` | For self-hosted OpenAI-compatible servers | — |
| `AUTONOMA_ADMIN_PASSWORD` | If set, enables server-key admin login in the web UI | — |
| `AUTONOMA_TTS_ENABLED` / `AUTONOMA_TTS_PROVIDER` | Toggle + backend: `omnivoice` / `none` | `false` / `none` |
| `AUTONOMA_MAX_AGENTS` | Cap on concurrent agents | `8` |
| `AUTONOMA_WS_SEND_QUEUE_MAX` / `AUTONOMA_WS_SEND_TIMEOUT_SECONDS` | Per-connection backpressure: events queued for one client before it is dropped, and how long a single send may block | `2000` / `10` |
| `AUTONOMA_OUTPUT_DIR` | Where agent-created files land | `./output` |
| `AUTONOMA_DATA_DIR` | SQLite character database location | `./data` |

See [`docs/configuration.md`](./docs/configuration.md) for the full list.

## Adding VRM models

VRM metadata lives in a single JSON file — add an entry, run the sync
script, done.

1. Drop `yourmodel.vrm` into `web/public/vrm/`.
2. Add an entry to [`web/src/components/vtuber/vrmCatalog.json`](./web/src/components/vtuber/vrmCatalog.json):

   ```json
   "yourmodel.vrm": {
     "character": "Display Name",
     "title": "Optional longer title for LICENSES.md",
     "author": "Author Handle",
     "url": "https://hub.vroid.com/...",
     "uploaded": "2026-04-21",
     "license": {
       "avatarUse": "Allow",
       "violentActs": "Allow",
       "sexualActs": "Allow",
       "corporateUse": "Allow",
       "individualCommercialUse": "Allow",
       "redistribution": "Allow",
       "alterations": "Allow",
       "attribution": "Not required"
     }
   }
   ```

3. `cd web && npm run vrm:sync-licenses` — regenerates `public/vrm/LICENSES.md`.

Agents are assigned to VRMs deterministically via a djb2 hash of their
name, so the same agent keeps the same character across sessions.

## Harness Engineering

Runtime policy for each swarm run — routing, loop limits, decision
strategies, safety levels, mood transitions, and more — lives in the
`harness_policies` table and is resolved per-`start` command. Users
pick a preset in the Idle screen's ⚙ panel and/or override specific
sections; the merged policy is validated before the swarm boots.

- **Presets** — per-user and a system default. CRUD via
  `/api/harness/presets`. The default is read-only; users can save
  tweaks as new presets.
- **Validation** — two orthogonal layers on top of Pydantic:
  dangerous combinations (e.g. `code_execution=disabled` +
  `harness_enforcement=off`) are rejected for everyone, admin-only
  values (e.g. `safety.enforcement_level=off`, `loop.max_rounds>200`)
  are rejected for non-admins. See
  [`src/autonoma/harness/validation.py`](./src/autonoma/harness/validation.py).
- **Observability** — each run records `session_id`, `preset_id`,
  overridden sections, effective policy, and strategy picks. Fetch via
  `GET /api/session/{id}/metadata`; global rollups at
  `GET /api/harness/metrics` (admin). Emitted as `session.metadata`
  over the WS event bus when a run ends.
- **Schema for the UI** — `GET /api/harness/schema` introspects
  `HarnessPolicyContent` at runtime and returns per-field type / default /
  enum options / numeric bounds. Add a new `Literal` value to the
  Pydantic model and the frontend form picks it up with no TS change.

### Policy model and strategy registry

The typed shape of every knob lives in
[`src/autonoma/harness/policy.py`](./src/autonoma/harness/policy.py) —
`HarnessPolicyContent` plus nine Pydantic sub-policies, with `ge`/`le`
bounds on numeric fields and `Literal[...]` enums on every algorithmic
branch. Validation runs in three layers: (1) Pydantic field-level
constraints, (2) cross-field combination checks in
[`harness/validation.py`](./src/autonoma/harness/validation.py), and
(3) the strategy registry in
[`src/autonoma/harness/strategies.py`](./src/autonoma/harness/strategies.py),
which auto-seeds itself by introspecting every `Literal` value in the
policy model and ensures each enum slot resolves to a registered
callable — drift between the schema and runtime dispatch is a startup
error, not a silent no-op.

### Deployment notes

- Migrations are version-gated and apply automatically on startup
  (see [`src/autonoma/db/engine.py`](./src/autonoma/db/engine.py)).
  `harness_policies` is migration 003; the framework uses
  `create_all(checkfirst=True)` plus a `schema_version` counter so
  re-running the process against a populated DB is a safe no-op.
- Set `AUTONOMA_SESSION_SECRET` in production — without it, cookie
  sessions are signed with an ephemeral per-process secret and every
  restart logs every user out.
- Admin-only harness policies require a cookie-session user with
  `role=admin`. The legacy WS admin-password path also grants
  `is_admin` for the connection's `start` command.
- Autonoma runs as a single process: live runs and WebSocket rooms are
  held in memory, so run one API instance per deployment. A restart
  interrupts live runs; they can be resumed from the web UI.
- Releases are cut from a version tag — see
  [`docs/releasing.md`](./docs/releasing.md). Every push to `main` deploys.

## Docker deployment

```bash
docker compose up -d
# API     → http://localhost:3479
# Web UI  → http://localhost:3478
```

An Nginx reverse-proxy config for `autonoma.koala.ai.kr` lives in
[`nginx/`](./nginx/). See [`docker-compose.prod.yml`](./docker-compose.prod.yml)
for the production deployment.

## Tests

```bash
uv run pytest tests/ -v                      # CI adds a 65% coverage gate
uv run ruff check src tests && uv run pyright
cd web && npm test                           # vitest (frontend state reducer and helpers)
# Structural parity between English and Korean READMEs:
python scripts/check_readme_drift.py
```

Two docs and the frontend's event types are generated from the Python
source, and tests fail when they are stale. After changing a setting or
an event, regenerate them:

```bash
uv run python scripts/gen_config_docs.py     # docs/configuration.md
uv run python scripts/gen_event_types.py     # web/src/lib/generated/events.ts, docs/events.md
```

## License

VRM assets are individually licensed under VRoid Hub terms — see
[`web/public/vrm/LICENSES.md`](./web/public/vrm/LICENSES.md). The rest of
the project is unreleased; open an issue if you need a license clarified.
