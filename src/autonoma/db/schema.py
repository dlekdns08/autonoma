"""SQLAlchemy Core table definitions for the persistent character DB.

We use Core (not the ORM) because character state is a small, bounded
record and we don't want Session/lazy-loading complexity. Everything is
accessed via ``sqlalchemy.insert/select/update`` with explicit binds.

Design notes
────────────
- Every character has a stable ``character_uuid`` (string) independent of
  its display name. Names can collide across sessions; the uuid can't.
- ``seed_hash`` — md5 of ``f"{role}:{name}:autonoma-world-v1"`` — is the
  deterministic key the swarm already uses in ``AgentBones.from_role``.
  We index it to enable "give me the same character as last time for this
  role+name combination".
- ``rarity`` is persisted on the character row and drives the revival
  policy: legendary → always revived, everything else → per-run decision.
- Graveyard rows are immutable; once an agent dies they stay dead forever
  in the sense that the DB still holds their tombstone.
- Wills are short messages an agent leaves when they die. Loaded into the
  opening narrator/spawn context of future runs that rehire the same
  character (if they somehow come back) or into the graveyard UI for
  everyone else.
- Keep nullable columns minimal; use explicit defaults at insert time so
  schema evolution stays predictable.
"""

from __future__ import annotations

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)

metadata = MetaData()


# ── characters ─────────────────────────────────────────────────────────
# One row per distinct character ever spawned. Re-visiting a role+name
# seed returns this exact row; the registry owns that lookup.
characters = Table(
    "characters",
    metadata,
    Column("character_uuid", String(36), primary_key=True),
    Column("seed_hash", String(32), nullable=False, index=True),
    Column("name", String(64), nullable=False),
    Column("role", String(128), nullable=False),
    Column("species", String(32), nullable=False),
    Column("species_emoji", String(8), nullable=False),
    Column("catchphrase", String(128), nullable=False, default=""),
    Column("rarity", String(16), nullable=False, default="common"),
    # cumulative, across every run the character has lived through
    Column("level", Integer, nullable=False, default=1),
    Column("total_xp_earned", Integer, nullable=False, default=0),
    Column("runs_survived", Integer, nullable=False, default=0),
    Column("runs_died", Integer, nullable=False, default=0),
    Column("tasks_completed_lifetime", Integer, nullable=False, default=0),
    Column("files_created_lifetime", Integer, nullable=False, default=0),
    # json blob; keeps ``stats`` (debugging/patience/chaos/wisdom/speed)
    # and any trait list without forcing more tables. Access via json1.
    Column("traits_json", Text, nullable=False, default="[]"),
    Column("stats_json", Text, nullable=False, default="{}"),
    # Last known mood/title flavor; purely cosmetic
    Column("last_mood", String(32), nullable=False, default=""),
    Column("voice_id", String(64), nullable=False, default=""),
    Column("is_alive", Integer, nullable=False, default=1),  # 0/1
    Column("first_seen_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("last_seen_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    # Migration 012 — retirement / ghost lifecycle (#2). NULL while the
    # character is still active; set to retirement timestamp when the
    # honourable-retirement criteria fire.
    Column("retired_at", DateTime, nullable=True),
    # Migration 012 — compacted memoir text (#3). The latest compaction
    # is kept here as a fast read; the full version trail lives in
    # ``character_memoirs``.
    Column("memoir_text", Text, nullable=False, default=""),
    Column("memoir_version", Integer, nullable=False, default=0),
    # No unique constraint on (seed_hash, name): when a non-legendary
    # character dies, the next run with the same seed spawns a *new* row
    # (fresh uuid) so the graveyard row stays intact. The registry picks
    # the right row at lookup time (alive > dead legendary > create new).
)

Index("ix_characters_seed", characters.c.seed_hash)


# ── projects ──────────────────────────────────────────────────────────
# One row per swarm run. A "project" here means: a single AgentSwarm.run()
# invocation that was persisted. Tracks outcome so we can tell the story
# of a character's arc across the runs they were in.
projects = Table(
    "projects",
    metadata,
    Column("project_uuid", String(36), primary_key=True),
    Column("name", String(128), nullable=False, default=""),
    Column("description", Text, nullable=False, default=""),
    Column("goal", Text, nullable=False, default=""),
    Column("status", String(16), nullable=False, default="running"),
    Column("rounds_used", Integer, nullable=False, default=0),
    Column("max_rounds", Integer, nullable=False, default=30),
    Column("started_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("ended_at", DateTime, nullable=True),
    Column("exit_reason", String(32), nullable=False, default=""),
    Column("final_answer", Text, nullable=False, default=""),
)


# ── project_participants ──────────────────────────────────────────────
# Many-to-many between projects and characters. Holds per-run outcomes
# for each character: did they survive, how much XP did they earn, etc.
project_participants = Table(
    "project_participants",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("role_in_run", String(128), nullable=False, default=""),
    Column("xp_earned", Integer, nullable=False, default=0),
    Column("tasks_completed", Integer, nullable=False, default=0),
    Column("files_created", Integer, nullable=False, default=0),
    Column("survived", Integer, nullable=False, default=1),  # 0/1
    Column("death_cause", String(64), nullable=False, default=""),
    Column("joined_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("left_at", DateTime, nullable=True),
    UniqueConstraint("project_uuid", "character_uuid", name="uq_pp_project_char"),
)


# ── character_stats_history ───────────────────────────────────────────
# Append-only snapshots taken at project end, so we can draw a graph of
# a character's stat growth across their career.
character_stats_history = Table(
    "character_stats_history",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("level", Integer, nullable=False, default=1),
    Column("total_xp_earned", Integer, nullable=False, default=0),
    Column("stats_json", Text, nullable=False, default="{}"),
    Column("recorded_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)


# ── relationships ─────────────────────────────────────────────────────
# Directional. (from_uuid -> to_uuid) persisted at project end. On the
# next run where both characters are present, trust is seeded from here.
relationships = Table(
    "relationships",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "from_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "to_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("trust", Float, nullable=False, default=0.5),
    Column("familiarity", Integer, nullable=False, default=0),
    Column("shared_tasks", Integer, nullable=False, default=0),
    Column("conflicts", Integer, nullable=False, default=0),
    Column("sentiment", String(16), nullable=False, default="neutral"),
    Column("last_interaction", Text, nullable=False, default=""),
    Column("updated_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    UniqueConstraint("from_uuid", "to_uuid", name="uq_relationship_directed"),
)

Index("ix_rel_from", relationships.c.from_uuid)
Index("ix_rel_to", relationships.c.to_uuid)


# ── agent_journal ─────────────────────────────────────────────────────
# Feature #5 — persistent diary/memory/notable events per character
# across sessions. One row per journal entry; the character's
# "autobiography" is an aggregation query over these rows.
#
# ``kind`` is free-form but we prefer a short controlled vocabulary:
#   diary  — AgentDiary.write() output
#   memory — MemoryEntry (lesson/success/failure/observation)
#   lore   — narrative engine event that mentions this character
#   note   — user-written pinned note shown on the profile page
agent_journal = Table(
    "agent_journal",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("kind", String(16), nullable=False, default="diary"),
    Column("round_number", Integer, nullable=False, default=0),
    Column("mood", String(32), nullable=False, default=""),
    Column("text", Text, nullable=False),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)

Index("ix_journal_char_kind", agent_journal.c.character_uuid, agent_journal.c.kind)


# ── personas ──────────────────────────────────────────────────────────
# Feature #6 — shareable agent templates. A persona bundles the bones
# seed + a voice profile reference + a VRM preference + free-form
# prompt style notes. Import a persona to spawn an agent that looks,
# sounds, and talks like someone else's design.
personas = Table(
    "personas",
    metadata,
    Column("id", String(36), primary_key=True),  # uuid4
    Column(
        "owner_user_id",
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,  # NULL = imported anonymous / built-in
        index=True,
    ),
    Column("name", String(64), nullable=False),
    Column("role", String(128), nullable=False, default="coder"),
    Column("seed_string", String(255), nullable=False),  # drives AgentBones
    Column("voice_profile_id", String(36), nullable=True),  # voice_profiles.id
    Column("vrm_file", String(64), nullable=False, default=""),
    Column("prompt_style", Text, nullable=False, default=""),
    Column("tags_json", Text, nullable=False, default="[]"),
    Column("is_public", Integer, nullable=False, default=0),  # 0/1
    Column("download_count", Integer, nullable=False, default=0),
    # Migration 012 — persona breeding (#13). JSON list of parent
    # persona ids when this persona was bred from two existing ones.
    # Empty for hand-authored personas.
    Column("parent_persona_ids", Text, nullable=False, default="[]"),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)

Index("ix_personas_public", personas.c.is_public)


# ── graveyard ─────────────────────────────────────────────────────────
# One row per death. A character CAN die multiple times if they're
# revived in later runs — each death gets its own tombstone so the
# visual graveyard tells the full story.
graveyard = Table(
    "graveyard",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("died_at_round", Integer, nullable=False, default=0),
    Column("cause", String(64), nullable=False, default="unknown"),
    Column("epitaph", Text, nullable=False, default=""),
    Column("died_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)


# ── wills ─────────────────────────────────────────────────────────────
# A character's final message at the moment of death. The display layer
# pulls these for graveyard rendering + eulogy context.
wills = Table(
    "wills",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("text", Text, nullable=False, default=""),
    Column("written_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)


# ── famous_quotes ─────────────────────────────────────────────────────
# Memorable one-liners a character said. Curated by the narrator at the
# end of each run (top 1-2 quotes per project). Shown in the character's
# profile / the hall of fame overlay.
famous_quotes = Table(
    "famous_quotes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("text", Text, nullable=False, default=""),
    Column("round_number", Integer, nullable=False, default=0),
    Column("saved_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)


# ── file_history ────────────────────────────────────────────────────────
# Feature 9: Every file artifact created during a session is versioned
# here. The ``content`` column stores the full text; the list endpoint
# intentionally omits it to avoid large payloads.
file_history = Table(
    "file_history",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, nullable=False, index=True),
    Column("path", String(512), nullable=False),
    Column("content", Text, nullable=False, default=""),
    Column("created_by", String(64), nullable=False, default=""),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("version_number", Integer, nullable=False, default=1),
)

Index("ix_file_history_session_path", file_history.c.session_id, file_history.c.path)


# ── run_summary ──────────────────────────────────────────────────────────
# Feature 12: One row per completed swarm run. Inserted at run completion
# so cross-run analytics ("compare run A vs run B") are possible without
# touching the per-run observability layer.
run_summary = Table(
    "run_summary",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, nullable=False),
    Column("goal", Text, nullable=False, default=""),
    Column("started_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("completed_at", DateTime, nullable=True),
    Column("agent_count", Integer, nullable=False, default=0),
    Column("task_count", Integer, nullable=False, default=0),
    Column("tasks_done", Integer, nullable=False, default=0),
    Column("tasks_failed", Integer, nullable=False, default=0),
    Column("total_rounds", Integer, nullable=False, default=0),
    Column("llm_calls", Integer, nullable=False, default=0),
    Column("preset_id", String(36), nullable=False, default=""),
    Column("policy_hash", String(32), nullable=False, default=""),
)


# ── session_checkpoint ────────────────────────────────────────────────────
# Feature 30: Periodic serialized snapshots of ProjectState. One row per
# checkpoint (upserted by session_id + round_number). The ``state_json``
# column holds the full JSON dump of ProjectState. Supports future resume.
session_checkpoint = Table(
    "session_checkpoint",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, nullable=False),
    Column("round_number", Integer, nullable=False, default=0),
    Column("state_json", Text, nullable=False, default="{}"),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    UniqueConstraint("session_id", "round_number", name="uq_checkpoint_session_round"),
)

Index("ix_checkpoint_session", session_checkpoint.c.session_id)


# ── world_event_log ───────────────────────────────────────────────────────
# Feature 10: Persistent log of world events processed by WorldEventLedger.
# Complements the in-memory ledger with durable queryability across sessions.
world_event_log = Table(
    "world_event_log",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("event_type", String(64), nullable=False, default=""),
    Column("title", String(256), nullable=False, default=""),
    Column("description", Text, nullable=False, default=""),
    Column("round", Integer, nullable=False, default=0),
    Column("triggered_by", String(64), nullable=False, default="system"),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)

Index("ix_world_event_log_round", world_event_log.c.round)
Index("ix_world_event_log_type", world_event_log.c.event_type)


# ── mocap_clips ───────────────────────────────────────────────────────────
# User-recorded motion capture clips. Payload is gzipped JSON of a
# ``MocapClip`` (frontend format: version=1, humanoid bone quaternion
# tracks + VRM expression tracks, rig-agnostic). Kept in-column because
# clips are small (< 100 KB compressed) and rarely updated.
mocap_clips = Table(
    "mocap_clips",
    metadata,
    Column("id", String(36), primary_key=True),  # uuid4
    Column(
        "owner_user_id",
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    ),
    Column("name", String(128), nullable=False),
    # The .vrm filename used when recording. Participates in rig-
    # independence checks only; playback is not limited to this VRM.
    Column("source_vrm", String(64), nullable=False),
    Column("duration_s", Float, nullable=False),
    Column("fps", Integer, nullable=False),
    Column("frame_count", Integer, nullable=False),
    Column("payload_gz", LargeBinary, nullable=False),
    Column("size_bytes", Integer, nullable=False),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    # Playback-fetch timestamp used by the orphan-clip sweeper (admin
    # query only — never auto-delete). Seeded to the current timestamp
    # at insert time, bumped by ``get_clip_payload`` on every successful
    # read, and carried forward by migration 010 for pre-existing rows.
    Column(
        "last_accessed_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)


# ── mocap_bindings ────────────────────────────────────────────────────────
# Global (site-wide) trigger → clip bindings, keyed by VRM character file.
# Any agent rendered with ``vrm_file`` plays ``clip_id`` when the matching
# trigger (mood / emote / state / manual) fires. Single row per
# (vrm_file, kind, value) so setting a new clip just upserts.
mocap_bindings = Table(
    "mocap_bindings",
    metadata,
    Column("vrm_file", String(64), nullable=False),
    Column("trigger_kind", String(16), nullable=False),  # mood|emote|state|manual
    Column("trigger_value", String(64), nullable=False),
    Column(
        "clip_id",
        String(36),
        ForeignKey("mocap_clips.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    ),
    Column(
        "updated_by",
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    ),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    UniqueConstraint(
        "vrm_file",
        "trigger_kind",
        "trigger_value",
        name="pk_mocap_bindings",
    ),
)

# ── generated_gestures ───────────────────────────────────────────────────
# Self-authored signature moves (see ``autonoma.gestures``). One row per
# (agent name, trigger). The payload is the same gzipped ``MocapClip``
# wire format as ``mocap_clips`` so the stage plays it unchanged; the
# score is kept so a gesture can be re-expanded or shown in the editor.
generated_gestures = Table(
    "generated_gestures",
    metadata,
    Column("id", String(36), primary_key=True),  # uuid4
    Column("agent_name", String(64), nullable=False, index=True),
    Column("character_uuid", String(36), nullable=False, server_default=""),
    Column("trigger_kind", String(16), nullable=False),  # mood|emote|state|manual
    Column("trigger_value", String(64), nullable=False),
    Column("name", String(64), nullable=False),
    Column("score_json", Text, nullable=False),
    Column("payload_gz", LargeBinary, nullable=False),
    Column("duration_s", Float, nullable=False),
    Column("fps", Integer, nullable=False),
    Column("frame_count", Integer, nullable=False),
    Column("source", String(16), nullable=False, server_default="llm"),  # motion|llm|fallback
    Column("model", String(64), nullable=False, server_default=""),
    Column("votes_up", Integer, nullable=False, server_default="0"),
    Column("votes_down", Integer, nullable=False, server_default="0"),
    Column("status", String(16), nullable=False, server_default="active"),  # active|retired
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    UniqueConstraint(
        "agent_name",
        "trigger_kind",
        "trigger_value",
        "status",
        "created_at",
        name="uq_generated_gestures_slot",
    ),
)

Index(
    "ix_generated_gestures_lookup",
    generated_gestures.c.agent_name,
    generated_gestures.c.trigger_kind,
    generated_gestures.c.trigger_value,
    generated_gestures.c.status,
)

Index(
    "ix_mocap_bindings_vrm",
    mocap_bindings.c.vrm_file,
    mocap_bindings.c.trigger_kind,
    mocap_bindings.c.trigger_value,
)


# ── voice_profiles ────────────────────────────────────────────────────────
# Per-character reference-audio profiles for zero-shot voice cloning
# (OmniVoice / k2-fsa).
#
# Storage layout, historical → current:
#   v1 (migration 006): ``ref_audio`` LargeBinary (NOT NULL). WAV bytes
#       stored in-column. Simple but bloats DB backups and blocks nginx
#       sendfile for the audio preview endpoint.
#   v2 (migration 007): ``ref_audio_path`` String (nullable) added; both
#       columns made nullable. New uploads go to
#       ``{data_dir}/voice_refs/{id}.{ext}`` and the column stores the
#       basename only. Reads prefer the path; missing path falls back to
#       the legacy BLOB so old rows keep working with zero downtime.
#       A future migration can drop the BLOB column once all rows are
#       migrated — out of scope for this change.
voice_profiles = Table(
    "voice_profiles",
    metadata,
    Column("id", String(36), primary_key=True),  # uuid4
    Column(
        "owner_user_id",
        String(36),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    ),
    Column("name", String(128), nullable=False),
    Column("ref_text", Text, nullable=False, default=""),
    # Legacy BLOB — kept nullable for rows written in v1 (before the
    # filesystem migration). New writes leave this NULL and populate
    # ``ref_audio_path`` instead.
    Column("ref_audio", LargeBinary, nullable=True),
    # Basename of the ref audio file inside ``{data_dir}/voice_refs/``.
    # Storing the basename (not an absolute path) so the deployment
    # root can move without a DB migration.
    Column("ref_audio_path", String(128), nullable=True),
    Column("ref_audio_mime", String(32), nullable=False, default="audio/wav"),
    Column("duration_s", Float, nullable=False, default=0.0),
    Column("size_bytes", Integer, nullable=False, default=0),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)


# ── voice_bindings ────────────────────────────────────────────────────────
# Global (site-wide) vrm_file → voice_profile mapping. Mirrors the mocap
# pattern: one row per VRM character, admin-editable from the /voice page,
# broadcast via the ``voice.bindings.updated`` WS event so every live
# viewer picks up the new voice without reconnecting.
voice_bindings = Table(
    "voice_bindings",
    metadata,
    Column("vrm_file", String(64), primary_key=True),
    Column(
        "profile_id",
        String(36),
        ForeignKey("voice_profiles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    ),
    Column(
        "updated_by",
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    ),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)


# ── voice_transcripts ─────────────────────────────────────────────────────
# Append-only log of every successful ASR transcription. Distinct from
# voice_bindings/voice_profiles (which manage TTS assets) — this is the
# user→agent direction of the voice round-trip.
#
# Why log? Three concrete uses:
#   1. Audit / replay — operators can see what utterances drove which
#      swarm decisions when reviewing a stream after the fact.
#   2. Debugging — when a transcript looks garbled the operator wants to
#      compare partial→final convergence and the ASR error rate.
#   3. Future ML — re-transcribing with a better model later requires
#      we kept the original text + timing.
#
# We *don't* persist the raw audio bytes by default — those are large
# and the user already consented to a transient transcription, not to
# audio retention. ``audio_path`` is reserved for a future opt-in.
voice_transcripts = Table(
    "voice_transcripts",
    metadata,
    Column("id", String(36), primary_key=True),
    Column(
        "user_id",
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    # session id this transcript came from. ``None`` for /voice studio
    # round-trips that aren't tied to a swarm session. Indexed so the
    # dashboard can show "what did people say in run X".
    Column("session_id", Integer, nullable=True, index=True),
    # ``stage`` differentiates batch (POST /api/voice/command) from the
    # final pass of streaming (POST-equivalent close on /api/voice/stream).
    # Partials are NOT logged — they're throwaway intermediates.
    Column("stage", String(16), nullable=False),
    Column("text", String(4096), nullable=False),
    # detected/hinted language (ISO 639-1 or empty for auto-detect).
    Column("language", String(8), nullable=False, server_default=""),
    # Transcription wall-clock cost in milliseconds. Useful for the
    # /api/voice/metrics dashboard query.
    Column("duration_ms", Integer, nullable=False, server_default="0"),
    # ``model`` snapshot so a future model rollover doesn't make old
    # rows ambiguous about which weights produced them.
    Column("model", String(128), nullable=False, server_default=""),
    # When the request was *routed* to an agent, this captures the
    # action — empty for studio testing where ``route=false`` was set.
    Column("route_action", String(32), nullable=False, server_default=""),
    Column("route_target", String(64), nullable=True),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
        index=True,
    ),
)


# ── earned_achievements ────────────────────────────────────────────────────
# Migration 012 — feature #12. Persistent record of every achievement a
# character has earned. ``achievement_id`` matches a key in
# ``world.ACHIEVEMENTS``; the row is created the first time it fires.
earned_achievements = Table(
    "earned_achievements",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("achievement_id", String(64), nullable=False),
    Column("tier", String(16), nullable=False, default=""),
    Column("earned_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    UniqueConstraint("character_uuid", "achievement_id", name="uq_earned_ach"),
)

Index("ix_earned_ach_char", earned_achievements.c.character_uuid)


# ── character_memoirs ─────────────────────────────────────────────────────
# Migration 012 — feature #3. Append-only history of compacted memoirs.
# Most lookups want the latest version, which is mirrored on
# ``characters.memoir_text`` / ``characters.memoir_version``; this table
# holds the trail so we can show the character growing across versions.
character_memoirs = Table(
    "character_memoirs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("version", Integer, nullable=False, default=1),
    Column("text", Text, nullable=False),
    # Source markers — what range of journal rows fed this memoir.
    Column("journal_id_start", Integer, nullable=False, default=0),
    Column("journal_id_end", Integer, nullable=False, default=0),
    Column("token_estimate", Integer, nullable=False, default=0),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    UniqueConstraint("character_uuid", "version", name="uq_memoir_char_version"),
)


# ── ghost_appearances ─────────────────────────────────────────────────────
# Migration 012 — feature #2. Each retired/dead character is recorded
# here so future runs can summon them as advisors or cameo dreams.
ghost_appearances = Table(
    "ghost_appearances",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column(
        "project_uuid",
        String(36),
        ForeignKey("projects.project_uuid", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("kind", String(16), nullable=False, default="dream"),  # dream|advice|cameo
    Column("round_number", Integer, nullable=False, default=0),
    Column("witnessed_by", String(64), nullable=False, default=""),
    Column("text", Text, nullable=False, default=""),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)


# ── session_anomalies ─────────────────────────────────────────────────────
# Migration 012 — feature #18. Per-round flags emitted by the anomaly
# detector. The AB-compare view (#19) joins these to ``run_summary``.
session_anomalies = Table(
    "session_anomalies",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, nullable=False, index=True),
    Column("round_number", Integer, nullable=False, default=0),
    Column(
        "kind", String(32), nullable=False
    ),  # repetition|mood_drift|file_churn|stall|llm_error_burst
    Column("severity", String(8), nullable=False, default="warn"),  # info|warn|crit
    Column("details_json", Text, nullable=False, default="{}"),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)


# ── viewer_bets ───────────────────────────────────────────────────────────
# Migration 012 — feature #4. Channel-point style viewer bets on swarm
# events. Resolution is server-side at boss kill / round close.
viewer_bets = Table(
    "viewer_bets",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, nullable=False, index=True),
    Column("market_id", String(64), nullable=False, index=True),
    Column("question", String(256), nullable=False, default=""),
    Column("opened_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("closes_at_round", Integer, nullable=False, default=0),
    Column("resolved_at", DateTime, nullable=True),
    Column("winning_option", String(64), nullable=False, default=""),
    Column("status", String(16), nullable=False, default="open"),  # open|locked|resolved|cancelled
    UniqueConstraint("session_id", "market_id", name="uq_viewer_bet_market"),
)


viewer_bet_entries = Table(
    "viewer_bet_entries",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "market_id",
        String(64),
        nullable=False,
        index=True,
    ),
    Column("session_id", Integer, nullable=False, index=True),
    Column("viewer_id", String(64), nullable=False, index=True),
    Column("display_name", String(64), nullable=False, default=""),
    Column("option", String(64), nullable=False),
    Column("stake", Integer, nullable=False, default=10),
    Column("placed_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("payout", Integer, nullable=False, default=0),
    UniqueConstraint("market_id", "session_id", "viewer_id", name="uq_bet_entry"),
)


# ── live_quests ───────────────────────────────────────────────────────────
# Migration 012 — feature #14. Operator/viewer-authored quest cards
# voted on, then injected as a swarm-wide buff/objective for one round.
live_quests = Table(
    "live_quests",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("session_id", Integer, nullable=False, index=True),
    Column("text", String(256), nullable=False),
    Column("votes", Integer, nullable=False, default=0),
    Column(
        "status", String(16), nullable=False, default="proposed"
    ),  # proposed|active|completed|skipped
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("activated_round", Integer, nullable=True),
    Column("completed_round", Integer, nullable=True),
)


# ── quest_templates ───────────────────────────────────────────────────────
# Reusable quest text snippets saved by a user. Lets the host re-propose
# a frequently used quest card without retyping it. Scoped per-user:
# every CRUD path checks ``owner_user_id == current_user.id`` (admins
# don't get a cross-tenant view because templates are intentionally a
# personal scratchpad — not a marketplace like ``personas``).
#
# The ``text`` column mirrors ``live_quests.text`` (VARCHAR(256)) so a
# template can always be proposed as-is without truncation.
quest_templates = Table(
    "quest_templates",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "user_id",
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("text", String(256), nullable=False),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)

Index("ix_quest_templates_user", quest_templates.c.user_id)


# ── custom_achievements ─────────────────────────────────────────────────
# Migration 014 — Custom Achievement DSL MVP. Admins can define new
# badges via a small JSON DSL stored verbatim in ``definition_json``.
# The evaluator (``autonoma.custom_achievements``) loads enabled rows,
# tracks per-character counters, and persists wins into
# ``earned_achievements`` so the existing badge surface picks them up
# without further changes. ``id`` is the DSL id (matches the catalog
# lookup key on the existing achievements path) so we can stash custom
# achievement ids in ``earned_achievements.achievement_id`` directly.
custom_achievements = Table(
    "custom_achievements",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("definition_json", Text, nullable=False),
    Column(
        "created_by",
        String(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    ),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    Column("enabled", Integer, nullable=False, default=1),  # 0/1
)


# ── custom_achievement_progress ─────────────────────────────────────────
# Per-character running counter for each custom achievement. Bumped by
# the event-bus handlers; once ``count >= threshold`` we award via the
# normal :func:`autonoma.achievements_db.record_achievement` path.
custom_achievement_progress = Table(
    "custom_achievement_progress",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "achievement_id",
        String(64),
        ForeignKey("custom_achievements.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "character_uuid",
        String(36),
        ForeignKey("characters.character_uuid", ondelete="CASCADE"),
        nullable=False,
    ),
    # ``scope_key`` is ``"lifetime"`` or ``"session:<id>"``; combined
    # with achievement_id + character_uuid this gives a unique counter.
    Column("scope_key", String(64), nullable=False, default="lifetime"),
    Column("count", Integer, nullable=False, default=0),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    UniqueConstraint("achievement_id", "character_uuid", "scope_key", name="uq_cap_scope"),
)


# ── viewer_points ────────────────────────────────────────────────────────
# Channel-points economy MVP. One row per viewer; the balance is the
# running total of earned (watch heartbeats, votes) minus spent (world
# actions like the cookie drop). We deliberately keep this independent
# of the play-money ``viewer_bets`` ledger — that one is per-session and
# resets per stream, whereas ``viewer_points`` is global to the viewer.
viewer_points = Table(
    "viewer_points",
    metadata,
    Column("viewer_id", String(64), primary_key=True),
    Column("balance", Integer, nullable=False, default=0),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)


# ── clips ────────────────────────────────────────────────────────────────
# Highlight Clip Generator MVP. One row per uploaded clip blob. The actual
# bytes live on disk at ``{data_dir}/clips/{id}.{ext}`` (the column stores
# the absolute path captured at write time); the row is just metadata +
# pointer. ``mime`` is whatever the browser's MediaRecorder declared
# (webm/mp4 variants). ``duration_ms`` is what the recorder reported —
# server-side trust only, the upload path doesn't re-probe the file.
clips = Table(
    "clips",
    metadata,
    Column("id", String(36), primary_key=True),  # uuid4
    Column("session_id", Integer, nullable=False, index=True),
    Column(
        "owner_id",
        String(36),
        nullable=False,
        index=True,
    ),
    Column("title", String(128), nullable=False, default=""),
    Column("duration_ms", Integer, nullable=False, default=0),
    Column("mime", String(64), nullable=False, default="video/webm"),
    Column("file_path", String(512), nullable=False),
    Column(
        "created_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)


# ── viewer_drafts ─────────────────────────────────────────────────────────
# Viewer Fantasy Draft MVP — viewers on ``/watch/<code>`` pick a 3-agent
# roster pre/during a run. Score = sum of agents' XP-gained +
# achievements * 10 in the current session, computed live from the
# swarm's in-memory stats (see :mod:`autonoma.draft`). One row per
# (viewer_id, session_id); resubmitting overwrites ``picks_json``.
viewer_drafts = Table(
    "viewer_drafts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("viewer_id", String(64), nullable=False, index=True),
    Column("session_id", Integer, nullable=False, index=True),
    # JSON array of exactly three agent names. Stored as TEXT for SQLite
    # portability — the API layer validates the shape (3 distinct
    # strings) so we never have to decode untrusted JSON downstream.
    Column("picks_json", Text, nullable=False, default="[]"),
    # Display label cached so the scoreboard doesn't have to join back
    # to ``users`` for every render. Falls back to a viewer_id-prefix
    # when the caller is a guest with no friendly name.
    Column("viewer_name", String(64), nullable=False, default=""),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
    UniqueConstraint("viewer_id", "session_id", name="uq_viewer_draft_session"),
)

Index("ix_viewer_drafts_session", viewer_drafts.c.session_id)


# ── character_run_xp ──────────────────────────────────────────────────────
# Migration 018 — Viewer Fantasy Draft durable scoreboard. Mirrors the
# swarm's in-memory ``AgentStats.total_xp_earned`` for the *current* run
# so the draft scoreboard survives swarm crashes/restarts. One row per
# (session_id, character_uuid); upserted from the per-round world-stats
# tick. Unlike ``characters.total_xp_earned`` (which is the cross-run
# lifetime aggregate flushed once at run-end), this table is the
# *per-session* slice that the draft uses as a durable mirror.
character_run_xp = Table(
    "character_run_xp",
    metadata,
    Column("session_id", Integer, primary_key=True),
    Column("character_uuid", String(36), primary_key=True, index=True),
    Column("xp", Integer, nullable=False, default=0),
    Column(
        "updated_at",
        DateTime,
        nullable=False,
        server_default=func.current_timestamp(),
    ),
)

Index("ix_character_run_xp_session", character_run_xp.c.session_id)


# ── swarm_runs ────────────────────────────────────────────────────────────
# Migration 020 — durable registry of swarm runs, the basis for resuming
# a run after a crash, a restart or a stop.
#
# ``session_id`` values are a per-process counter that restarts at 1, so
# ``session_checkpoint`` rows from before a restart cannot be told apart
# from the new process's. A run is therefore identified by ``run_id``
# (uuid hex), and this row carries everything needed to start it again:
# the goal, the policy selection, the latest ``ProjectState`` and the
# round it was taken at. API keys are never stored; a resumed run uses
# the credentials of whoever resumes it.
swarm_runs = Table(
    "swarm_runs",
    metadata,
    Column("run_id", String(32), primary_key=True),
    Column("owner_user_id", String(64), nullable=True, index=True),
    Column("goal", Text, nullable=False, default=""),
    Column("project_name", String(128), nullable=False, default=""),
    Column("max_rounds", Integer, nullable=False, default=30),
    Column("preset_id", String(64), nullable=True),
    Column("overrides_json", Text, nullable=True),
    # running | finished | stopped | failed | interrupted | superseded
    Column("status", String(16), nullable=False, default="running", index=True),
    Column("round_number", Integer, nullable=False, default=0),
    Column("state_json", Text, nullable=False, default=""),
    Column("resumed_from", String(32), nullable=True),
    Column("short_code", String(12), nullable=False, default=""),
    Column("session_id", Integer, nullable=False, default=0),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("updated_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)
