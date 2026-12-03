# Changelog

All notable changes to this project are documented here. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project adheres to [Semantic Versioning](https://semver.org/) once it
ships a tagged release.

Until then, dates mark feature packs and the `Unreleased` section
captures work in flight.

## [Unreleased]

### Changed
- Frontend: the swarm view's state transitions are a pure function,
  `reduceSwarmState` (`web/src/lib/swarmReducer.ts`), with unit tests;
  `useSwarm` keeps the connection, auth, toasts and voice. The speech
  request that sat inside the state updater (and so ran twice under
  React StrictMode) now runs once per event.
- Large modules split without behaviour changes: `autonoma.world` is a
  facade over ten submodules; `api.py` (2,477 → 1,750 lines) delegates
  session state, viewer guardrails, snapshots and startup to `_api_*`
  modules; `agents/swarm.py` (2,389 → 1,452 lines) inherits the world
  simulation from `agents/swarm_world.py`. Import paths are unchanged.
- Ignored exceptions are counted: a logging handler on `autonoma.*`
  feeds `autonoma_handled_exceptions_total{module,type,level}` for every
  record that carries an exception, the handlers that used to `pass` go
  through `autonoma.errors.swallowed` / `reap`, and ruff `S110`/`S112`
  reject new silent ones. A sandbox policy that cannot add the data dir
  to `denyRead` now logs a warning instead of nothing.
- CI: the README parity check is the structural script and now blocks;
  Playwright runs strict against the committed macOS baselines instead
  of writing (and passing) missing ones. `README.ko.md` regains the
  2026-05 feature-pack section it was missing.

### Removed
- `.env.example` no longer documents `AUTONOMA_COORDINATOR_URL` and
  `AUTONOMA_PERSISTENT_AGENT_IDENTITIES`; nothing ever read them.

### Fixed
- Eleven events the frontend already handled were emitted on the bus but
  never forwarded to browsers, so their toasts and counters never fired:
  `sandbox.run_started/finished`, `director.plan_failed`,
  `director.stall_escalated`, `director.review_auto_approved`,
  `message.sent`, `workspace.complete`, `achievement.earned`,
  `achievement.tier_complete`, `quest.proposed`, `quest.activated`. The
  achievement ticker listened for a server-only event and now uses
  `achievement.earned`. `quest.*` events raised from REST routes go to
  their session's room instead of a site-wide broadcast.
- A slow or stalled WebSocket viewer no longer stalls the swarm: every
  connection has a bounded outbox drained by its own writer task, and a
  client that overflows it or blocks a send past the timeout is closed
  with code 1013 (`AUTONOMA_WS_SEND_QUEUE_MAX`,
  `AUTONOMA_WS_SEND_TIMEOUT_SECONDS`, `autonoma_ws_clients_dropped_total`).

### Added
- `docs/architecture.md`: the path of a run, a module map, what state
  survives a restart, and the conventions for events, settings,
  migrations and ignored exceptions.
- Resumable runs. Every run is registered in a new `swarm_runs` table
  (migration 020) under a durable run id and its project state is saved
  at each round boundary. Runs left `running` by a dead process are
  marked `interrupted` at startup; interrupted, stopped, failed and
  out-of-rounds runs can be continued with the `resume` WebSocket
  command (`AgentSwarm.restore`: the roster is respawned, finished work
  kept, in-flight tasks requeued, the round counter continues).
  `GET /api/runs/resumable` lists them and the idle screen offers an
  "이어하기" button. A resumed room asks for its previous short code so
  shared links keep working. API keys are never stored with a run.
- `autonoma.events` is the single list of events a browser can receive;
  `scripts/gen_event_types.py` generates `web/src/lib/generated/events.ts`
  (`ServerEventName`, `ServerEventPayloads`) and `docs/events.md` from it,
  and the WebSocket message handler is typed with the union. The server
  answers the client's `ping` with `pong`.
- `docs/configuration.md`: generated reference of every setting, grouped
  by the sections in `config.py` (`scripts/gen_config_docs.py`, checked
  by the test suite). At startup the API lists the enabled switches and
  warns about `AUTONOMA_*` variables that match no setting.
- Settings `omnivoice_model_id` and `vibevoice_revision` replace direct
  environment reads in the TTS backends.
- Tag-driven releases: `release.yml` publishes a GitHub release from the
  matching changelog section after `scripts/release_notes.py` verifies
  the tag against `pyproject.toml` (`docs/releasing.md`).
- Eval harness gates and history: `--fail-on-crash`, `--min-ci-pass`,
  `--min-completion` (per-variant, exit 1), `--history FILE`, and a
  `summary.json` next to the report. CI runs the stub dry run on every
  push; `eval.yml` runs a budget-capped live suite weekly / on dispatch.
- MCP `get_run_status` tool: poll a run started with `start_swarm_headless`
  (round, task counts, agent states, list-price cost; run_summary once
  finished); `list_sessions` carries round and cost.
- `scripts/motion_server_kimodo.py`: NVIDIA Kimodo (SMPL-X) wrapped in the
  text-to-motion server contract; `autonoma.gestures.kimodo` converts AMASS
  axis-angle poses (z-up) to SMPL-22 quaternions (y-up, +z facing) with slerp
  resampling.
- Claude SDK OpenTelemetry spans ride the configured OTLP exporter
  (`AUTONOMA_OTEL_CONTENT_MODE`, swarm session as conversation id), and
  `GET /api/billing/summary` (admin) reads billed USD by day/model plus
  token usage from the Usage & Cost API (`AUTONOMA_ANTHROPIC_ADMIN_API_KEY`).
- Server-side compaction on demand at the agent history cap
  (`AUTONOMA_AGENT_COMPACTION=server`, beta `compact-2026-09-04`): the
  trail is summarized into a signed block instead of dropped;
  `agent.compacted` event.
- Turn-scoped operator notes (`clear_at: next_user_message`, beta) and
  `agent.progress` status lines from `thinking.display: "updates"`
  (`AUTONOMA_TURN_SCOPED_NOTES`, `AUTONOMA_THINKING_UPDATES`).
- Text-timed viseme lip-sync: `agent.speech_audio_start` carries the
  spoken text; the browser builds a Hangul/kana/Latin vowel timeline
  against the audio's real length (`web/src/lib/visemes.ts`) and the VRM
  mouth opens into the right vowel instead of a drifting cycle.
- Eval harness (`python -m autonoma.eval`): fixed goal suites × named
  variants, interleaved scheduling under a hard `--budget-usd`, objective
  CI-pass metric alongside self-reported completion, `--dry-run` stub.
- List-price cost accounting (`autonoma.pricing`), prompt-cache hit rate,
  a per-round `swarm.cost` event and a hard `AUTONOMA_SWARM_BUDGET_USD` cap.
- Multiagent hosted deep work (`AUTONOMA_MANAGED_MULTIAGENT`): lead with a
  roster of copies of itself and a Haiku 5.5 Test runner;
  `deepwork.subagent_started/finished` events.
- Text-to-motion gesture backend (`AUTONOMA_GESTURE_MOTION_BACKEND=http`):
  external motion server contract, SMPL-22 → VRM retarget, velocity
  validation, DSL fallback.
- Playwright E2E + visual regression (`web/e2e`, `npm run e2e`, CI job
  `e2e`): mocked HTTP/WebSocket backend with a fixed cast, a smoke test
  per route, a pixel check that a real VRM renders on the OBS green
  screen, and screenshot baselines (OBS overlay, dashboard, login).
- MCP server rebuilt on the official `mcp` SDK (`MCPServer`, formerly
  `FastMCP`): the standard streamable-HTTP transport is served at `/mcp`
  (stateless, JSON responses) with the same five tools, typed arguments
  and `X-MCP-Token` gate. The legacy `POST /mcp/jsonrpc` endpoint stays
  and dispatches through the same tool registry. `mcp>=2.3` is now a
  core dependency.
- Native tool-use decision protocol: each permitted action is a strict
  tool (`agents/actions.py`); the model calls exactly one per round and
  large inputs stream via `eager_input_streaming`. `AUTONOMA_DECISION_PROTOCOL`
  keeps the JSON-in-text contract available (`json`, default on vLLM).
- Append-only per-agent conversation history with `tool_result` turns,
  prompt-cache breakpoints, and a bounded reset (`AUTONOMA_AGENT_HISTORY_ROUNDS`).
- Spectator hints reach the worker agents as mid-conversation
  `role: system` operator notes (`AutonomousAgent.receive_operator_note`),
  folded into the user turn on models without that feature.
- Two-tier model/effort config: `AUTONOMA_WORKER_MODEL` (default
  `claude-haiku-5-5` on Anthropic), `AUTONOMA_DIRECTOR_EFFORT` / `AUTONOMA_WORKER_EFFORT`.
- `srt` auto-provisioning: the API lifespan and the CLI runner install the
  pinned `@anthropic-ai/sandbox-runtime` into `data/sandbox-runtime/` when
  it is missing (`AUTONOMA_SANDBOX_AUTO_INSTALL`); the Docker image installs
  it globally with Node.js.
- Lightweight sandboxing: `run_code` prefers Anthropic's sandbox runtime
  (`srt`) when installed — no network, writes confined to the scratch
  dir, credential/dotfile reads denied, memory and process caps via
  `ulimit` inside the sandbox (memory enforced on Linux; macOS ignores
  RLIMIT_AS, the wall-clock timeout is the backstop) —
  falling back to sandbox-exec / bwrap / rlimit (`AUTONOMA_SANDBOX_BACKEND`).
  Deep-work sessions now run bash under Claude Code's OS sandbox with a
  domain allow-list and `acceptEdits` instead of `bypassPermissions`.
- Managed Agents (`autonoma.managed`, opt-in): `worker_backend=managed_agents`
  runs each task as an outcome-driven hosted session (rubric drafted from
  the task, per-character memory store attached, outputs copied back);
  dreams consolidate a run's sessions into the character's memories;
  cron-scheduled deployments and a verified webhook receiver under
  `/api/managed/*` (admin).
- Director interventions: on a stall or overdue task the Director asks
  the planning model for one directive (nudge / reassign / spawn /
  approve review / wait) via tool use; spectator hints reach that call
  as an operator-channel system message. `director.intervention` event.
- Advisor tool (`advisor_20260301`): `AUTONOMA_ADVISOR_MODEL` lets the
  Haiku 5.5 worker executor consult a stronger model mid-turn.
- Deep work extras: Agent SDK file checkpointing, advisory task budget,
  and a predefined `tester` sub-agent.
- Self-authored gestures (`autonoma.gestures`): a motion-family DSL,
  procedural expander, joint-limit/velocity validator, LLM choreographer
  with procedural fallback, `generated_gestures` table (migration 019),
  `/api/gestures` (list / clip / generate / vote) and `gesture.*` events.
  `AUTONOMA_GESTURE_GEN_ENABLED` composes signature moves at spawn.
- Deep work: `AUTONOMA_WORKER_BACKEND=agent_sdk` delegates each task a
  worker picks up to a Claude Agent SDK session in `output/<project>/`
  (`agents/deepwork.py`, optional extra `agent-sdk`); streams
  `agent.tool_use` / `deepwork.*` events, registers touched files as
  artifacts, and completes the task with the session's summary.
- `stop_reason: refusal` handling (`agent.refusal` event, idle turn) and
  server-side `fallbacks: "default"` on models that support it.
- `pytest-cov` coverage reporting + CI summary.
- `[tool.ruff.format]` config and `ruff format --check` step in CI.
- Pre-commit hooks (ruff lint + format, EOF/whitespace, gitleaks secret scan).
- `pyright` static type checking in basic mode.
- Frontend test runner: Vitest + `@testing-library/react` with jsdom.
- Dependabot weekly PRs for `uv`, `npm`, and `github-actions`.
- CodeQL workflow (Python + JS/TS) on push, PR, and weekly schedule.
- Pull request template with test-plan checklist.
- New extracted modules: `_api_ws.py`, `_api_cookies.py`, `_api_headless.py`
  (carved out of the 4,608-line `api.py`; public import paths preserved).
- Test file `tests/test_voice_store_crud.py` (11 tests for the
  `voice/store.py` CRUD surface, including FS+DB consistency on insert
  rollback and migration-007 legacy fallback).

### Security
- SSRF guard on user-supplied vLLM `base_url` (guest HTTP endpoint and WS
  auth): private, loopback, link-local and reserved targets are refused in
  production.
- Rate limits on `/api/auth/login`, `/signup`, `/guest` (per IP; login also
  per username); minimum signup password length 8.
- `/docs`, `/redoc`, `/openapi.json` off in production; `/metrics` requires
  `AUTONOMA_METRICS_TOKEN` there.
- Baseline security headers on API and web responses; `X-Powered-By` removed.
- `AUTONOMA_GUEST_MODE=off` to refuse guest sessions.
- Web container published on loopback only; healthcheck fixed (IPv4).
- CI: pull requests never run on a self-hosted runner; workflow tokens
  read-only.
- Dependencies: next 16.4.6, starlette 1.10, fastapi 0.162, python-multipart
  0.0.33, anyio, certifi, pydantic-settings; npm transitive fixes.

### Changed
- CI: the runner is configurable via the `CI_RUNNER` repository
  variable with a GitHub-hosted fallback (`ubuntu-latest`), and the job
  has a 30-minute `timeout-minutes` ceiling. Pyright stays non-blocking
  until the remaining backlog is cleared; the coverage gate stays at 55.
- `autonoma.api` split into routers: auth/admin users, harness, workspace
  (files, templates, history, agent memory, export), runs/checkpoints,
  health, models and mocap now live under `autonoma.routers.*`; the DB
  persistence helpers moved to `autonoma._api_persist`. Paths, auth
  dependencies, status codes and registration order are unchanged and
  every name previously importable from `autonoma.api` is re-exported.
  `api.py` went from ~4,600 to ~2,400 lines.
- `anthropic` SDK 0.92 → 2.x (API version `2026-10-21`): `temperature`
  is no longer sent to Claude (OpenAI/vLLM still honour it); responses
  are read by block type (5.x models emit `thinking` blocks first);
  `AUTONOMA_MAX_TOKENS` default 8192 → 16384 because thinking counts.
- OpenAI fallback catalog moved off the retiring gpt-4o / o1 ids (live
  `/v1/models` remains authoritative).
- Default model `claude-sonnet-4-6` → `claude-sonnet-5-5`; fallback
  catalog and UI lists moved to the 5.5 generation.
- `api.py` shrank from 4,608 → ~4,300 lines after the three extractions.
- CI workflow gained `ruff check`, `ruff format --check`, `pyright`,
  coverage, and a README-drift warning.

### Fixed
- `run_code` failed on every call where bubblewrap is installed but
  cannot create user namespaces (Ubuntu 24.04 AppArmor default, many
  containers, CI runners): the sandbox now probes bwrap once and falls
  back with a warning; `srt` on Linux is gated on the same probe.
- pyright: 70 errors → 0 (incl. a real bug in `coordinator/store.py`
  where an id collision built an invalid `MatchInvite`); CI's pyright
  step is now blocking.
- `/obs` (an OBS browser source) rendered the site-wide theme and BGM
  buttons into the stream, with the BGM button covering the record
  button; they are now hidden on broadcast routes (`GlobalChrome`). On
  the dashboard the same floating buttons covered the footer `logout`
  link and the header status dot; both bars reserve room for them.
  Found by the new Playwright suite.
- Deep-work sessions could read the repo's `.env`, the SQLite DB under
  `data_dir`, and every secret in the server environment: the Agent SDK
  inherits the full environment and pre-approved file tools accept any
  absolute path. Sessions now get secret-looking variables blanked (the
  CLI's own Anthropic credential is kept), a PreToolUse hook confining
  Read/Write/Edit/Glob/Grep to the project workspace, and Read deny rules
  for `.env`, `data_dir` and credential dotfiles (also applied to the
  bash sandbox).
- Fetched web content reached the prompt unmarked; it is now fenced as
  `<untrusted_web_content>` with a rule not to follow instructions in it.
- Missing `llm_config_from_settings` import in `api.py` (NameError on
  scheduled headless runs).
- Missing `Any` import in `tts_worker.py` (NameError at instantiation).
- Duplicate `"determined"` mood key in `tui/renderer.py` (one branch
  was unreachable).
- Bogus `assert (a, b)` always-true assertion in `test_coordinator.py`.
- Ambiguous variable `l` in the world letter-recency check.
- Silent `except Exception: pass` in `tts_vibevoice.py` — now logs.

## 2026-05 Feature Pack

See [README.md](README.md#2026-05-feature-pack) for the full feature
list (12 additive surfaces: betting, achievements, ELO coordinator,
sign-language fingerspell, persona breeding, mocap-live, …).

## Earlier feature packs

Earlier waves of changes are recorded in commit history rather than
backfilled here. Run `git log --oneline --since=2026-01-01` for the
full timeline.
