"""Configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ``extra="ignore"`` — pydantic-settings 2.x defaults to ``forbid``,
    # which is too strict for our deploy. The shared ``.env`` file
    # carries variables consumed by other libraries (HF_TOKEN for
    # huggingface_hub, ANTHROPIC_API_KEY for anthropic SDK, etc.) that
    # are intentionally NOT mirrored as Settings fields — those SDKs
    # read straight from the OS environment. Without ``ignore`` every
    # such variable raises ``ValidationError: extra_forbidden`` and
    # crashes the launchd worker on startup.
    model_config = {
        "env_prefix": "AUTONOMA_",
        "env_file": ".env",
        "extra": "ignore",
    }

    # ── Deployment environment ──
    # ``development`` expands the default CORS allow-list to include
    # localhost:3000/3478 so the local dev server and docker-compose web
    # container both work out of the box. ``production`` ships NO
    # defaults — the operator must supply ``cors_allow_origins`` as a
    # comma-separated list.
    environment: Literal["development", "production"] = "production"

    # Comma-separated list of origins to allow. Always merged with the
    # environment default above; wildcards are not supported to keep
    # ``allow_credentials=True`` safe.
    cors_allow_origins: str = ""

    # ── Admin account ──
    # Set this to enable an admin login that can use server-side API keys.
    # If empty, everyone must supply their own key.
    admin_password: str = ""

    # ── Cookie session auth ──
    # Secret used to sign the ``autonoma_session`` cookie. If unset, a
    # random dev-only value is generated at startup (with a loud log)
    # so cookies don't silently become forgeable across restarts in
    # production.
    session_secret: str | None = None

    # ── LLM provider keys (server-side; only accessible to admin) ──
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    # ── vLLM (OpenAI-compatible) ──
    vllm_base_url: str = ""  # e.g. http://localhost:8080/v1
    vllm_api_key: str = ""  # optional bearer token

    # ── Default provider/model used when admin authenticates ──
    provider: Literal["anthropic", "openai", "vllm"] = "anthropic"
    # Director model: goal decomposition, final synthesis.
    model: str = "claude-sonnet-5-5"
    # Worker agents' model. Empty → ``claude-haiku-5-5`` on Anthropic
    # (≈30× cheaper than the Director tier for the per-round decide
    # loop), same as ``model`` on other providers. Set explicitly to
    # pin a different tier.
    worker_model: str = ""
    # Output cap per request. Thinking tokens count toward this on the
    # 5.x generation (thinking is always on), so it must leave room for
    # reasoning *and* the reply.
    max_tokens: int = 16384
    # Thinking depth per tier (``output_config.effort`` on Anthropic,
    # ``reasoning_effort`` on OpenAI reasoning models). Empty → provider
    # default. The 5.x generation has no ``temperature``; effort is the
    # only cost/quality knob.
    director_effort: Literal["", "low", "medium", "high", "xhigh", "max"] = "high"
    worker_effort: Literal["", "low", "medium", "high", "xhigh", "max"] = "low"
    # Sampling temperature — OpenAI/vLLM only. The Claude API removed it
    # in ``anthropic-version: 2026-10-21``; ``None`` → provider default.
    temperature: float | None = None
    # How agents express their per-round action: native tool use
    # (``tool_use``), JSON-in-text (``json``), or ``auto`` (tool use on
    # Anthropic/OpenAI, JSON on vLLM).
    decision_protocol: Literal["auto", "tool_use", "json"] = "auto"
    # Rounds of append-only conversation an agent keeps before its
    # history is reset (the situation report always carries the full
    # project state, so a reset only loses the model's own reasoning
    # trail). Keeps the cached prefix bounded.
    agent_history_rounds: int = 12
    # What happens at the round cap: ``server`` asks the API for an
    # on-demand summary (beta ``compact-2026-09-04``) and continues from
    # the signed compaction block, so the agent keeps its reasoning trail
    # ("I already tried X") across the cap; ``reset`` drops the trail
    # (the old behaviour, and the fallback when the provider/model has no
    # compaction or the summary call fails).
    agent_compaction: Literal["server", "reset"] = "server"
    # Operator notes / viewer hints travel as turn-scoped system messages
    # (``clear_at: "next_user_message"``, beta): the note has system
    # authority for the round it lands in, then stops rendering — so a
    # spectator's "wave!" doesn't keep steering the agent twelve rounds
    # later. Off → the note stays in force for the whole history window.
    turn_scoped_notes: bool = True
    # ``thinking.display: "updates"`` (beta): the model's one-line
    # progress notes between tool calls come back as text while the
    # reasoning stays hidden. They are emitted as ``agent.progress`` and
    # shown as a status line on stage. Only models that support the
    # display mode get it; others run with the default display.
    thinking_updates: bool = True

    # ── Managed Agents (autonoma.managed) ──
    # ``worker_backend=managed_agents`` runs each task as an outcome-driven
    # hosted session; ``managed_memory_enabled`` attaches a per-character
    # memory store; ``managed_dreams_enabled`` consolidates a run's sessions
    # into those stores when the swarm finishes ("the character dreams").
    managed_environment_name: str = "autonoma-workspace"
    managed_agent_name: str = "Autonoma Worker"
    managed_networking: Literal["limited", "unrestricted"] = "limited"
    managed_outcome_max_iterations: int = 3
    managed_memory_enabled: bool = True
    managed_dreams_enabled: bool = False
    managed_dream_model: str = "claude-sonnet-5-5"
    # Multiagent deep work: the hosted worker becomes a lead that can hand
    # self-contained sub-tasks to copies of itself and test runs to a
    # cheaper ``Test runner`` agent (each in its own thread, shared
    # workspace). Sub-threads appear on stage as temporary characters.
    # Dynamic workflows (many parallel threads) stay off unless enabled —
    # they multiply token spend.
    managed_multiagent: bool = False
    managed_workflows: bool = False
    managed_worker_model: str = "claude-haiku-5-5"

    # ── Self-authored gestures (autonoma.gestures) ──
    # When on, every spawned worker gets a small set of signature moves
    # composed by an LLM choreographer (cached per agent name + trigger;
    # ≈1k output tokens on the worker tier each). Off → the stage keeps
    # the hand-written gestures. Manual generation via POST /api/gestures
    # works regardless of this flag.
    gesture_gen_enabled: bool = False
    gesture_gen_model: str = ""  # empty → worker model
    gesture_gen_effort: Literal["", "low", "medium", "high", "xhigh", "max"] = "low"
    # ``kind:value`` triggers generated at spawn. ``emote:@mood`` expands
    # to the emote icon of the agent's current mood.
    gesture_gen_signature_triggers: list[str] = [
        "state:celebrating",
        "state:thinking",
        "emote:@mood",
    ]
    # A gesture whose net votes fall to this value is retired and
    # regenerated on next use.
    gesture_retire_net_votes: int = -3
    # Text-to-motion: ``http`` asks an external motion server (any
    # motion-diffusion model behind the contract in
    # ``autonoma.gestures.motion``) first and falls back to the procedural
    # DSL when it is unreachable or its output fails validation.
    gesture_motion_backend: Literal["procedural", "http"] = "procedural"
    gesture_motion_url: str = ""
    gesture_motion_timeout_s: float = 60.0

    # ── Code sandbox backend (run_code) ──
    # ``auto`` prefers Anthropic's sandbox runtime (``srt``: seatbelt /
    # bubblewrap + proxy network filtering, no container, no root) when
    # it is on PATH, then the OS-native primitives. Install with
    # ``npm i -g @anthropic-ai/sandbox-runtime``.
    sandbox_backend: Literal["auto", "srt", "seatbelt", "bwrap", "rlimit"] = "auto"
    srt_binary: str = ""  # explicit path to ``srt``; empty → PATH, then the local install
    # On startup, install ``srt`` into ``data_dir/sandbox-runtime/`` when it
    # is missing and ``npm`` is available (no global install, no root).
    sandbox_auto_install: bool = True
    srt_version: str = "0.0.81"

    # ── Run cost cap ──
    # Hard stop when a swarm run's list-price spend (LLM calls priced by
    # ``autonoma.pricing`` + deep-work session costs) reaches this many
    # USD. 0 → off. Checked once per round, so the final figure can pass
    # the cap by at most one round of calls.
    swarm_budget_usd: float = 0.0

    # ── Advisor tool ──
    # Pairs the cheap worker executor with a stronger advisor consulted
    # mid-turn (server-side ``advisor_20260301``). Empty → off. Valid
    # pairings: a Haiku 5.5 / Sonnet 5.5 executor may advise with
    # ``claude-opus-5-5``. Capped per request by ``advisor_max_uses``.
    advisor_model: str = ""
    advisor_max_uses: int = 2

    # ── Director interventions ──
    # When a stall or overdue task is detected the Director asks the
    # planning-tier model for ONE directive (nudge, reassign, spawn,
    # approve a review, or wait) instead of only applying rule-based
    # unblocking. Spectator hints reach that call as operator notes.
    director_llm_interventions: bool = True
    director_intervention_cooldown_rounds: int = 3

    # ── Deep work (Claude Agent SDK) ──
    # ``native``: workers build one file per round through the decide
    # loop. ``agent_sdk``: a worker that picks up a task delegates the
    # building to a Claude Code session in ``output/<project>/`` (needs
    # ``uv sync --extra agent-sdk``; the SDK bundles the CLI binary and
    # reads ANTHROPIC_API_KEY from the environment). The session's text
    # and tool calls stream to the stage as speech / ``agent.tool_use``.
    worker_backend: Literal["native", "agent_sdk", "managed_agents"] = "native"
    deep_work_model: str = ""  # empty → ``model`` (the planning tier)
    deep_work_effort: Literal["", "low", "medium", "high", "xhigh", "max"] = "medium"
    deep_work_max_turns: int = 40
    deep_work_max_budget_usd: float = 1.0  # 0 → no budget cap
    deep_work_timeout_s: float = 900.0
    deep_work_allowed_tools: list[str] = ["Read", "Write", "Edit", "Glob", "Grep", "Bash"]
    deep_work_disallowed_tools: list[str] = ["WebFetch", "WebSearch"]
    # Agent SDK extras: file checkpointing (undo on failure), an advisory
    # token budget the session paces itself against (0 → off; ≥ 20 000
    # when set), and a predefined ``tester`` sub-agent the session may
    # delegate test runs to.
    # OS-level sandbox for the session's bash commands (Claude Code's
    # seatbelt / bubblewrap sandbox): writes confined to the workspace,
    # network limited to ``deep_work_sandbox_allowed_domains``. With it
    # on, the session runs under ``acceptEdits`` (bash auto-approved only
    # when sandboxed) instead of ``bypassPermissions``. macOS/Linux only.
    deep_work_sandbox: bool = True
    deep_work_sandbox_allowed_domains: list[str] = [
        "pypi.org",
        "files.pythonhosted.org",
        "registry.npmjs.org",
    ]
    deep_work_checkpointing: bool = True
    deep_work_task_budget_tokens: int = 0
    deep_work_subagents: bool = True

    # ── Workspace ──
    output_dir: Path = Path("./output")

    # ── Persistent character database ──
    # Where the SQLite file lives. Default is a `data/` dir next to the
    # working directory so it survives across runs. In Docker this is
    # mounted to a named volume (`autonoma_db:/app/data`).
    data_dir: Path = Path("./data")
    db_filename: str = "autonoma.db"
    # Enable the persistent character registry. When False the swarm
    # behaves exactly as before (fresh characters every run, no memory
    # across sessions). Useful for tests and CI.
    persistent_characters: bool = True

    # ── TTS (agent voices) ──
    # Master kill-switch. When False no TTS module runs; agents are silent.
    tts_enabled: bool = False
    # Which backend to use: "omnivoice" | "vibevoice" | "none"
    # - ``omnivoice``: zero-shot cloning via k2-fsa/OmniVoice. Requires
    #   the ``omnivoice`` + ``torch`` packages installed. Device auto-
    #   detected: cuda > mps (Apple Silicon) > cpu.
    # - ``vibevoice``: Microsoft VibeVoice-1.5B via transformers
    #   (``trust_remote_code=True``). Multi-speaker dialogue model
    #   with the same zero-shot reference-audio cloning interface as
    #   OmniVoice — drop-in replacement for the /podcast feature.
    # - ``none``: stub that emits audio-start/end events without bytes —
    #   keeps the UI flowing while the model isn't available.
    tts_provider: Literal["omnivoice", "omnivoice-mlx", "vibevoice", "none"] = "none"

    # Hugging Face repo for the torch OmniVoice backend. The Docker
    # image pre-downloads this id at build time, so changing it at
    # runtime means a download on first use.
    omnivoice_model_id: str = "k2-fsa/OmniVoice"

    # ── OmniVoice-MLX-specific knobs ──
    # Override the model id for the MLX variant. Empty → falls back
    # to ``mlx-community/OmniVoice-bf16`` declared in
    # ``autonoma.tts_omnivoice_mlx``.
    omnivoice_mlx_model_id: str = ""

    # ── VibeVoice-specific knobs ──
    # Override the model id when you want a different size or fork.
    # Empty → falls back to ``microsoft/VibeVoice-Realtime-0.5B``
    # declared in ``autonoma.tts_vibevoice``. Note: the offline 1.5B
    # variant is NOT a drop-in replacement — see the long comment in
    # tts_vibevoice for why; pick a Realtime/streaming fork instead.
    vibevoice_model_id: str = ""
    # Pin the Hugging Face revision (commit / tag) of the VibeVoice
    # model for reproducible deploys. Empty → latest. The bare
    # ``VIBEVOICE_REVISION`` variable is still honoured.
    vibevoice_revision: str = ""
    # Output sample rate VibeVoice produces. The 1.5B model emits
    # 24 kHz mono; if you swap to a variant with a different rate,
    # set this so the WAV header matches.
    vibevoice_sample_rate: int = 24_000
    # Hard cap on generation length. VibeVoice's max-new-tokens window
    # roughly maps to total audio duration; ~4096 covers a ~30 s line
    # which is more than any single podcast turn we ever script.
    vibevoice_max_new_tokens: int = 4096
    # Budgets: soft caps per round / per session. When exceeded the
    # worker drops the line and emits ``agent.speech_audio_dropped``.
    #
    # Historical note: ``per_round`` was 800 and only reset by the
    # swarm's round tick (``SwarmRoom._tick``). Single-agent / direct
    # typing paths NEVER reset it, turning per_round into a
    # session-wide 800-char ceiling that silently dropped every
    # utterance after the first ~2 paragraphs. This was the main
    # driver of the "전체다 Speech로 안 되는" class of bug after the
    # OmniVoice perf tuning encouraged longer utterances. Bumped to
    # match MAX_TEXT_CHARS (2000) × a few utterances per round.
    tts_char_budget_per_round: int = 8000
    tts_char_budget_per_session: int = 200000
    # Rate limit: max TTS requests launched per minute, across the room.
    tts_rate_limit_per_minute: int = 40
    # When True, only the room owner hears TTS (server-side gate; viewer
    # audio is stripped). Used in Phase 4 once rooms exist — harmless now.
    tts_require_owner: bool = False
    # Language hint forwarded to the TTS client. OmniVoice is language-
    # agnostic (driven by the reference audio's language), so this is
    # advisory only — it still flows through for future backends.
    tts_default_language: str = "ko"

    # ── OmniVoice perf tuning ──
    # OmniVoice is a diffusion-style iterative decoder (NOT autoregressive),
    # so decode time scales LINEARLY with ``num_step``. Upstream default
    # is 32; 16 is indistinguishable for voice-cloning conditioning and
    # halves latency. Values below ~10 start to show artifacts.
    tts_num_step: int = 16
    # Classifier-free guidance. Upstream default 2.0 (CFG active) doubles
    # the forward pass because the model runs cond + uncond in a 2B
    # batch. 0.0 disables CFG entirely — combined with
    # ``tts_skip_uncond_forward`` below, the uncond half of the batch
    # is also skipped on the forward pass for a real ~2× speedup
    # (measured: 2.92s → 1.68s for a 6.5 s utterance on MPS).
    # Trade-off: g=0 is slightly less expressive than g=2 for voice
    # cloning. On ref-audio-driven profiles the difference is subtle,
    # but if voice characterisation degrades set this to 1.0 (skip
    # mixing math but still run CFG forward) or 2.0 (full CFG).
    tts_guidance_scale: float = 0.0
    # When True AND guidance_scale == 0, patch _generate_iterative to run
    # the forward on the cond half only (B rows instead of 2B). Falsy
    # guidance_scale is required because any non-zero scale needs uncond
    # logits to compute the CFG mix.
    tts_skip_uncond_forward: bool = True
    # OmniVoice has its own internal text chunking (splits long texts and
    # generates chunk-by-chunk, crossfades). Upstream thresholds 30 s /
    # 15 s are tuned for narration; for interactive dialogue we want
    # chunking to kick in MUCH earlier so the first sentence-ish starts
    # streaming to the browser while the rest is still synthesising.
    tts_chunk_threshold_s: float = 5.0
    tts_chunk_duration_s: float = 6.0
    # ``postprocess_output`` in OmniVoice does silence removal + fade
    # in/out + edge padding. For dialogue lines we don't need the extra
    # polish and it costs tens of ms per utterance.
    tts_postprocess: bool = False
    # Opt-in torch.compile on the speech LM. Can give 15-30 % more on
    # MPS but compile-time is multi-second and some graph captures still
    # fail on newer macOS. Off by default until empirically validated on
    # target hardware.
    tts_compile: bool = False

    # ── Swarm ──
    max_agents: int = 8
    tick_rate: float = 0.15  # TUI animation tick in seconds

    # ── Sandbox (agent code execution) ──
    sandbox_max_concurrent: int = 2
    sandbox_wall_time_sec: float = 8.0
    sandbox_cpu_time_sec: int = 5
    sandbox_memory_mb: int = 384
    sandbox_max_output_bytes: int = 64 * 1024

    # ── Observability ──
    trace_enabled: bool = True
    trace_dir: Path = Path("./traces")

    # ── Live / broadcast (feature #1, #2) ──
    # Secret shared with a streaming automation platform (Aitum, Streamer.bot,
    # or a custom Twitch/YouTube bridge). Webhooks arriving without this
    # secret in ``X-Autonoma-Signature`` are rejected.
    live_webhook_secret: str = ""
    # Auto-clip settings: when the listed events fire, a ``live.clip``
    # event is emitted with the clip metadata so the browser /obs page
    # grabs the last N seconds of MediaRecorder buffer.
    live_autoclip_enabled: bool = True
    live_autoclip_seconds: int = 20

    # ── Vision agent (feature #3) ──
    vision_agent_enabled: bool = False
    # Minimum seconds between auto-comments so the agent doesn't spam.
    vision_agent_cooldown_s: int = 60

    # ── Standup podcast (feature #10) ──
    standup_enabled: bool = False
    standup_output_dir: Path = Path("./output/standups")

    # ── External bridges (feature #8) ──
    slack_signing_secret: str = ""  # Slack Events API verification
    discord_webhook_secret: str = ""  # shared secret for inbound Discord

    # ── Memory RAG (feature #5) ──
    # When True and ``sentence-transformers`` is installed, AgentMemory
    # exposes ``recall_semantic`` for embedding-based retrieval; the
    # diary recall in ``agents/base.py`` opts in via this flag. When
    # False or the package is missing we silently fall back to keyword
    # substring search (the historical behaviour).
    memory_rag_enabled: bool = True
    # Override the multilingual default if a deployment cares about a
    # specific language or wants a smaller/larger model. Empty → uses
    # the default declared in ``autonoma.memory.embeddings``.
    memory_rag_model: str = ""

    # ── Live chat moderation ──
    # Comma-separated list of substrings (case-insensitive). Any
    # incoming chat message whose lowercased text contains one of these
    # is dropped silently with a 200 OK so spammers don't learn the
    # filter. Empty disables the filter (default — keeps current
    # behaviour).
    live_chat_word_filter: str = ""
    # Comma-separated list of usernames (case-insensitive) whose
    # messages are dropped. Quick mute without an external bot.
    live_chat_user_mutes: str = ""

    # ── Voice ASR (Phase 2-#4) ──
    # Server-side speech-to-text for voice commands. The default uses
    # CohereLabs/cohere-transcribe-03-2026 via HuggingFace transformers
    # — the model is gated, so the operator must accept its license and
    # set HF_TOKEN before launch. Set provider="none" to disable voice
    # commands entirely (e.g. on machines without GPU).
    voice_asr_provider: Literal["cohere", "none"] = "cohere"
    voice_asr_model: str = "CohereLabs/cohere-transcribe-03-2026"
    # Language hint forwarded to the processor. The Cohere model is
    # multilingual but performs best when the source language is given.
    voice_asr_default_language: str = "ko"

    # ── 2026-05 feature pack ──────────────────────────────────────────
    # #1 Swarm-vs-swarm coordinator. The coordinator HTTP service is
    # this same Autonoma instance — no separate URL needed for now;
    # peers POST to ``/api/coordinator/*`` directly. The shared HMAC
    # token is also reused as the MCP server's ``X-MCP-Token``.
    coordinator_token: str = ""

    # #3 Memoir compaction — every N rounds, agents whose journal grew
    # past the threshold get an LLM-summarised "memoir v+1" written to
    # ``character_memoirs``. Falsy values disable the loop.
    memoir_compact_every_rounds: int = 25
    memoir_compact_min_journal_chars: int = 4000

    # #2 Retirement / ghost lifecycle. Characters retire honourably
    # after surviving this many runs at level >= the threshold; their
    # condensed memoir lives on as ghost_appearances entries.
    retirement_min_runs: int = 12
    retirement_min_level: int = 8
    retirement_enabled: bool = True

    # #5 Auto highlight reel — when True, session-end emits a list of
    # candidate clip windows (boss kills, first PR, raid victories,
    # large donations). The frontend records the actual MP4.
    highlights_enabled: bool = True
    highlights_max_clips: int = 8

    # #8 MCP server. When True, the FastAPI app mounts an MCP /mcp
    # endpoint exposing core swarm tools.
    mcp_server_enabled: bool = False

    # #9 CI loop. When True, file artifacts trigger a sandboxed
    # ruff/pytest pass and failures are folded back into the agent's
    # next-round inbox as a fix-task.
    ci_loop_enabled: bool = False
    ci_loop_command: str = ""  # empty → auto-detect (ruff for .py, tsc for .ts)
    ci_loop_timeout_sec: float = 30.0

    # #10 OpenTelemetry exporter. When set, swarm round metrics go to
    # this OTLP endpoint in addition to the in-process tracer.
    otel_endpoint: str = ""
    otel_service_name: str = "autonoma"
    # Claude SDK spans (``anthropic.messages.create`` etc., GenAI
    # semantic conventions) ride the same tracer provider. ``content``
    # also exports prompts and responses — the backend then stores
    # conversations under its own retention; keep ``metadata_only``
    # unless that is wanted. The swarm session id is attached as the
    # span's conversation id so one run groups in the backend.
    otel_content_mode: Literal["metadata_only", "content"] = "metadata_only"
    # Admin API credential (``sk-ant-admin…`` or an unscoped key) for the
    # billed usage/cost reports behind ``GET /api/billing/summary``.
    # Never used for inference. Empty → the endpoint answers 503.
    anthropic_admin_api_key: str = ""
    prometheus_metrics_enabled: bool = True
    # In production (``session_secret`` set) ``/metrics`` requires
    # ``Authorization: Bearer <metrics_token>``; with no token configured
    # it answers 404. Dev mode stays open for local scraping.
    metrics_token: str = ""

    # ── WebSocket backpressure (see autonoma._api_ws) ──
    # Messages a single connection may have queued before it is treated
    # as too slow and disconnected (it resyncs from a snapshot on
    # reconnect). Token and audio-chunk events arrive in bursts, so this
    # is sized for seconds of lag, not for a stalled client.
    ws_send_queue_max: int = 2000
    # Seconds one message may take to be accepted by the client socket.
    # 0 disables the timeout.
    ws_send_timeout_seconds: float = 10.0

    # ── Hardening (see autonoma.security) ──
    # Interactive API docs (``/docs``, ``/redoc``, ``/openapi.json``).
    # Unset → on in dev, off in production.
    api_docs_enabled: bool | None = None
    # May a user-supplied LLM ``base_url`` (vLLM guests) point at a
    # loopback/private address? Unset → yes in dev, no in production —
    # otherwise the server can be used to probe its own network.
    allow_private_llm_urls: bool | None = None
    # Attempts per minute per client IP on login / signup / guest, and
    # per username on login. 0 disables the limiter.
    auth_rate_limit_per_minute: int = 10
    # ``open``: anyone with their own LLM key gets a guest session and can
    # run swarms on this server. ``off``: guest sessions are refused and
    # only approved accounts get in.
    guest_mode: Literal["open", "off"] = "open"

    # #11 Goal recommender — gates /api/inspire which calls the LLM to
    # suggest goals from a repo URL or file tree.
    inspire_enabled: bool = True

    # #15 Voice consent — require a recorded consent phrase before a
    # voice profile is usable as a TTS source.
    voice_consent_required: bool = False
    voice_consent_phrase_ko: str = "나는 이 음성을 Autonoma에서 사용하는 것에 동의합니다."
    voice_consent_phrase_en: str = "I consent to using this voice in Autonoma."

    # #16 VMC/OSC bridge — enable to broadcast bone/blendshape state to
    # a VRChat / VMC4U receiver over OSC UDP.
    vmc_bridge_enabled: bool = False
    vmc_host: str = "127.0.0.1"
    vmc_port: int = 39539

    # #18 Anomaly detection — emits ``session.anomaly`` events when a
    # round trips one of the heuristics (repetition, mood drift, file
    # churn). Persisted to session_anomalies for the AB compare view.
    anomaly_detection_enabled: bool = True
    # Sliding-window size in rounds for the detector. The default 10
    # works well for short demos; long-running headless swarms (>200
    # rounds) probably want 30-50 so a single noisy round doesn't
    # dominate the verdict.
    anomaly_window_rounds: int = 10

    # #4 Viewer betting — channel-points style. Disabled by default
    # because it interacts with chat moderation policy in some regions.
    viewer_betting_enabled: bool = False

    def resolved_worker_model(self) -> str:
        """Model for worker agents (see ``worker_model``)."""
        if self.worker_model:
            return self.worker_model
        if self.provider == "anthropic":
            return "claude-haiku-5-5"
        return self.model

    def model_post_init(self, __context: object) -> None:
        """Accept bare ANTHROPIC_API_KEY / OPENAI_API_KEY without the AUTONOMA_ prefix."""
        import os

        if not self.anthropic_api_key:
            self.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not self.openai_api_key:
            self.openai_api_key = os.environ.get("OPENAI_API_KEY", "")
        if not self.vibevoice_revision:
            self.vibevoice_revision = os.environ.get("VIBEVOICE_REVISION", "")
        # Resolve workspace paths to absolute so they don't drift with CWD
        # changes (uvicorn --reload, scheduled tasks, tests using chdir).
        self.output_dir = self.output_dir.expanduser().resolve()
        self.data_dir = self.data_dir.expanduser().resolve()
        self.trace_dir = self.trace_dir.expanduser().resolve()
        self.standup_output_dir = self.standup_output_dir.expanduser().resolve()


settings = Settings()

# Apply concurrency cap to the sandbox module at import time.
from autonoma.sandbox import configure_concurrency as _configure_sandbox_concurrency  # noqa: E402

_configure_sandbox_concurrency(settings.sandbox_max_concurrent)
