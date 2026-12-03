"""Agent Swarm - manages dynamic creation and lifecycle of autonomous agents.

Integrates world systems: relationships, world events, movement, round tracking.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Any

from autonoma.agents.base import AutonomousAgent
from autonoma.agents.director import DirectorAgent
from autonoma.agents.harness import get_harness
from autonoma.config import settings
from autonoma.db.registry import CharacterRegistry
from autonoma.errors import swallowed
from autonoma.event_bus import bus
from autonoma.harness import (  # noqa: F401 — imports trigger @register
    loop_strategies as _loop_strategies,
)
from autonoma.harness.policy import HarnessPolicyContent
from autonoma.harness.strategies import lookup as _strategy_lookup
from autonoma.llm import LLMConfig
from autonoma.models import (
    AgentMessage,
    AgentPersona,
    MessageType,
    Position,
    ProjectState,
    TaskStatus,
)
from autonoma.tracing import finish_run, start_run
from autonoma.world import (
    BossArena,
    Campfire,
    DebateArena,
    DreamEngine,
    FortuneCookieJar,
    GhostRealm,
    GossipNetwork,
    GuildRegistry,
    Leaderboard,
    Mood,
    MultiverseEngine,
    NarrativeEngine,
    PostOffice,
    QuestBoard,
    RelationshipGraph,
    TradingPost,
    WorldClock,
    WorldEventLedger,
    WorldEventType,
    apply_mood_contagion,
    check_achievements,
)

logger = logging.getLogger(__name__)

SPAWN_POSITIONS = [
    Position(x=5, y=3),
    Position(x=25, y=3),
    Position(x=45, y=3),
    Position(x=65, y=3),
    Position(x=5, y=10),
    Position(x=25, y=10),
    Position(x=45, y=10),
    Position(x=65, y=10),
]

AGENT_TIMEOUT_SECONDS = 90


class AgentSwarm:
    """Manages the self-organizing swarm of autonomous agents."""

    def __init__(
        self,
        llm_config: LLMConfig | None = None,
        registry: CharacterRegistry | None = None,
        policy: HarnessPolicyContent | None = None,
    ) -> None:
        self._llm_config = llm_config
        # Per-session policy snapshot. ``HarnessPolicyContent()`` is
        # behavior-equivalent to the pre-harness hardcoded defaults, so
        # legacy callers that construct a swarm without a policy keep
        # the previous semantics.
        self.policy: HarnessPolicyContent = policy or HarnessPolicyContent()
        self.agents: dict[str, AutonomousAgent] = {}
        self.director = DirectorAgent(llm_config=llm_config, policy=self.policy)
        self._running = False
        self._round = 0
        self._routed_message_ids: set[str] = set()
        # Scratchpad the routing strategy uses for state that must
        # persist across calls (e.g. round-robin cursor).
        self._routing_state: dict[str, Any] = {}
        # Per-agent mood snapshot so ``_emit_mood_changes`` can detect
        # direct ``agent.mood = Mood.X`` assignments (there are ~18 of
        # them across this file plus base.py) without forcing every call
        # site to go through an async helper.
        self._last_moods: dict[str, Mood] = {}

        # Persistent character registry. When None we use a disabled one,
        # which short-circuits every DB call so tests and one-shot scripts
        # don't need to spin up SQLite. Real server paths pass a real one.
        self.registry: CharacterRegistry = registry or CharacterRegistry(
            enabled=settings.persistent_characters,
        )
        # List[{character_uuid, round, cause, epitaph}] — populated by
        # _create_ghost so finish_project can persist it.
        self._deaths: list[dict[str, Any]] = []
        self._wills: list[dict[str, Any]] = []  # character_uuid may be None (registry off)
        # Captured by _run_loop just before it exits so the finally-block
        # persister gets the right exit reason.
        self._last_exit_reason: str = ""

        # Serialize the approve → spawn sequence so two concurrent
        # ``agent.spawn_requested`` events can't both read
        # ``len(self.agents) == max_agents - 1`` and each decide the
        # slot is free. The bus dispatches handlers via ``gather``, so
        # multiple instances of ``_on_spawn_request`` absolutely can run
        # interleaved once ``bus.emit`` resumes them.
        self._spawn_lock: asyncio.Lock = asyncio.Lock()

        # Per-agent cooldown populated by ``_on_recovery_needed``. While an
        # agent's name is in the map with ``until > loop.time()`` the round
        # loop skips their ``think_and_act`` call — this breaks the
        # "repeatedly fail parse → emit recovery_needed → nobody acts →
        # loop forever" pattern. Without this handler, the bus event fired
        # and nothing changed.
        self._agent_cooldown_until: dict[str, float] = {}

        # ── World Systems ──
        self.relationships = RelationshipGraph()
        self.world_events = WorldEventLedger()
        self.guilds = GuildRegistry()
        self.gossip = GossipNetwork()
        self.campfire = Campfire()
        self.debate_arena = DebateArena()
        self.leaderboard = Leaderboard()
        self.narrative = NarrativeEngine()
        self.world_clock = WorldClock()
        self.dreams = DreamEngine()
        self.quest_board = QuestBoard()
        self.trading_post = TradingPost()
        self.boss_arena = BossArena()
        # Phase 4-C — guild raids run alongside the existing boss
        # combat: the top-synergy guild starts a raid when a boss
        # spawns, and we mirror each member's hit into the raid so the
        # post-fight summary can split rewards by contribution.
        from autonoma.world.raids import RaidArena

        self.raid_arena = RaidArena()
        self.post_office = PostOffice()
        self.fortune_jar = FortuneCookieJar()
        self.ghost_realm = GhostRealm()
        self.multiverse = MultiverseEngine()

        self.director.position = Position(x=35, y=1)
        self.agents["Director"] = self.director

        # Wire the swarm's world systems into the director so _check_for_conflicts
        # can use them without creating a circular import or tight coupling.
        self.director._swarm_debate_arena = self.debate_arena
        self.director._swarm_relationships = self.relationships

        bus.on("agent.spawn_requested", self._on_spawn_request)
        bus.on("agent.recovery_needed", self._on_recovery_needed)

        # 2026-05 feature pack — session-scoped detectors. Lazy-allocated
        # because their session_id isn't known until ``run`` binds one.
        self._anomaly_detector: Any = None
        self._memoir_last_round: int = 0

    async def initialize(self, project: ProjectState) -> None:
        """Set up the swarm: director decomposes goal, agents get created."""
        project.agents.append(self.director.persona)
        await bus.emit("swarm.initializing", agent_count=1)

        tasks = await self.director.decompose_goal(project)

        # Wait for spawn events to process
        await asyncio.sleep(0.2)

        # Sync spawned agents into project state
        for name, agent in self.agents.items():
            if not any(a.name == name for a in project.agents):
                project.agents.append(agent.persona)

        await bus.emit(
            "swarm.ready",
            agent_count=len(self.agents),
            task_count=len(tasks),
        )

    async def run(self, project: ProjectState, max_rounds: int = 30) -> ProjectState:
        """Run the swarm's think-act loop until project is complete."""
        self._running = True
        self._round = 0

        model_name = self._llm_config.model if self._llm_config else settings.model
        recorder = start_run(goal=project.description or project.name, model=model_name)

        # Open a DB-persisted project row. Fire-and-forget failure: if the
        # DB is unreachable we log and degrade to disabled-registry mode
        # rather than crashing the swarm. (Important: never let persistence
        # block the run.)
        try:
            await self.registry.begin_project(
                name=project.name,
                description=project.description or "",
                goal=project.description or project.name,
                max_rounds=max_rounds,
            )
            # Opportunistically hydrate the director, and anyone already
            # spawned during initialize() before the registry was live.
            for agent in list(self.agents.values()):
                await self._hydrate_agent(agent)
        except Exception as exc:  # pragma: no cover — persistence is non-critical
            logger.warning("Registry begin_project failed, continuing without persistence: %s", exc)

        try:
            return await self._run_loop(project, max_rounds, recorder)
        finally:
            finish_run(recorder)
            await self._finish_registry(project)

    async def _hydrate_agent(self, agent: AutonomousAgent) -> None:
        """Fetch persisted state for ``agent`` from the registry and apply it
        to the in-memory instance. No-op when the registry is disabled."""
        if not self.registry.enabled:
            return
        try:
            live = await self.registry.hydrate(
                role=agent.persona.role,
                name=agent.name,
                bones_species=agent.bones.species,
                bones_species_emoji=agent.bones.species_emoji,
                bones_catchphrase=agent.bones.catchphrase,
                bones_rarity=agent.bones.rarity,
                bones_stats=agent.bones.stats,
                bones_traits=[t.value for t in agent.bones.traits],
            )
        except Exception as exc:  # pragma: no cover — non-critical
            logger.warning("Registry hydrate failed for %s: %s", agent.name, exc)
            return

        # Attach uuid so death/relationship persistence can find the right row.
        agent.character_uuid = live.character_uuid
        # Carry over the voice across sessions too — hearing the same
        # character narrated by the same voice is half the charm.
        if live.voice_id:
            agent.voice_id = live.voice_id
        else:
            # First time this character speaks: resolve now, store on
            # live so finish_project persists the profile id. No binding
            # for this VRM yet → leave voice_id blank; the next speech
            # will re-resolve and pick up a binding added after spawn.
            voice, _vrm = await agent._resolve_voice()
            if voice:
                live.voice_id = voice
        # Apply persisted growth: level + total XP carry over, stats carry over
        # (they hold lifetime averages). The per-run counters (tasks_completed
        # etc. on AgentStats) intentionally restart at 0 — AgentStats tracks
        # PER-RUN metrics; lifetime totals live on the DB row.
        if not live.is_new:
            agent.stats.level = live.level
            # Preserve XP progress into the next level by re-applying earned XP
            # relative to the new threshold.
            agent.stats.xp = 0
            # Seed memory with a short legacy note so the LLM knows they've
            # been here before. Only meaningful if they actually have history.
            legacy_bits: list[str] = []
            if live.runs_survived or live.runs_died:
                legacy_bits.append(
                    f"Career: {live.runs_survived} runs survived, {live.runs_died} runs died."
                )
            if live.past_wills:
                legacy_bits.append(f"Past last words: {live.past_wills[0]}")
            if live.past_epitaphs:
                legacy_bits.append(f"Epitaph on file: {live.past_epitaphs[0]}")
            if legacy_bits:
                agent.memory.remember(
                    " ".join(legacy_bits),
                    memory_type="lesson",
                    round_number=0,
                )

    async def _finish_registry(self, project: ProjectState) -> None:
        """Persist every per-run mutation back to the DB at run end."""
        if not self.registry.enabled or self.registry.project_uuid is None:
            return
        try:
            # Sync every cached LiveCharacter with the latest in-memory stats.
            for agent in self.agents.values():
                uid = getattr(agent, "character_uuid", None)
                if not uid:
                    continue
                live = next(
                    (c for c in self.registry.cached() if c.character_uuid == uid),
                    None,
                )
                if live is None:
                    continue
                live.level = agent.stats.level
                live.total_xp_earned = agent.stats.total_xp_earned
                live.tasks_completed_lifetime += agent.stats.tasks_completed
                live.files_created_lifetime += agent.stats.files_created
                live.last_mood = agent.mood.value if agent.mood else ""
                live.stats = dict(agent.bones.stats)

            # Build relationship list — only include edges with familiarity.
            # Build a name→uuid index once (O(n)) instead of calling
            # resolve_name inside the loop (which was O(n) per edge → O(n×m)).
            name_to_uuid: dict[str, str] = {}
            for c in self.registry.cached():
                if c.name and c.character_uuid:
                    name_to_uuid[c.name] = c.character_uuid

            rel_payload: list[dict[str, Any]] = []
            for (frm, to), rel in self.relationships._graph.items():
                if rel.familiarity <= 0:
                    continue
                frm_uuid = name_to_uuid.get(frm)
                to_uuid = name_to_uuid.get(to)
                if not (frm_uuid and to_uuid):
                    continue
                rel_payload.append(
                    {
                        "from_uuid": frm_uuid,
                        "to_uuid": to_uuid,
                        "trust": rel.trust,
                        "familiarity": rel.familiarity,
                        "shared_tasks": rel.shared_tasks,
                        "conflicts": rel.conflicts,
                        "sentiment": rel.sentiment,
                        "last_interaction": rel.last_interaction[:500],
                    }
                )

            # Survivors: every hydrated character whose name wasn't marked dead.
            dead_names = {d["name"] for d in self._deaths if "name" in d}
            survivors = [
                c.character_uuid for c in self.registry.cached() if c.name not in dead_names
            ]
            # Map death payloads to the registry's uuids (names can die before
            # their uuid is on the payload).
            death_rows: list[dict[str, Any]] = []
            for d in self._deaths:
                uid = d.get("character_uuid") or self.registry.resolve_name(d.get("name", ""))
                if uid:
                    death_rows.append(
                        {
                            "character_uuid": uid,
                            "round": d.get("round", self._round),
                            "cause": d.get("cause", "unknown"),
                            "epitaph": d.get("epitaph", ""),
                        }
                    )
            will_rows: list[dict[str, str]] = []
            for w in self._wills:
                uid = w.get("character_uuid") or self.registry.resolve_name(w.get("name", ""))
                if uid and w.get("text"):
                    will_rows.append({"character_uuid": uid, "text": w["text"]})

            exit_reason = self._last_exit_reason or "ended"
            status = "completed" if getattr(project, "completed", False) else "incomplete"

            await self.registry.finish_project(
                status=status,
                exit_reason=exit_reason,
                rounds_used=self._round,
                final_answer=getattr(project, "final_answer", "") or "",
                survivors=survivors,
                deaths=death_rows,
                wills=will_rows,
                relationships=rel_payload,
                famous=[],  # Phase 5 will populate this
            )
        except Exception as exc:  # pragma: no cover — non-critical
            logger.warning("Registry finish_project failed: %s", exc)

        # 2026-05 feature pack — honourable retirement (#2). After the
        # project is persisted, walk surviving characters and retire any
        # that have crossed the runs/level thresholds. Failures here
        # never block the session.
        if getattr(settings, "retirement_enabled", False):
            try:
                from autonoma.world.retirement import (
                    is_retirement_eligible,
                    retire_character,
                )

                # Walk every cached character that wasn't marked dead.
                # ``survivors`` above is a list of bare uuids (str), so it
                # has no level / runs metadata attached — read it from
                # the registry's cached LiveCharacter rows instead.
                for surv in self.registry.cached():
                    if surv.name in dead_names:
                        continue
                    uid = surv.character_uuid
                    if not uid:
                        continue
                    if is_retirement_eligible(
                        int(surv.runs_survived or 0),
                        int(surv.level or 1),
                    ):
                        await retire_character(
                            uid,
                            project_uuid=getattr(project, "uuid", None),
                        )
            except Exception:
                logger.exception("[retirement] sweep failed; continuing")

    async def _anomaly_tick(self) -> None:
        """Run the per-round anomaly detector (#18). No-op when disabled."""
        if not getattr(settings, "anomaly_detection_enabled", False):
            return
        if self._anomaly_detector is None:
            try:
                from autonoma.anomaly import AnomalyDetector
                from autonoma.context import current_session_id

                sid = current_session_id.get(None) or 0
                self._anomaly_detector = AnomalyDetector(session_id=int(sid or 0))
            except Exception:
                logger.exception("[anomaly] detector construction failed; disabling")
                self._anomaly_detector = False  # poison value
                return
        if self._anomaly_detector is False:
            return
        try:
            from autonoma.anomaly import record_anomaly

            # Feed current per-agent mood snapshot into the detector so the
            # mood_drift rule has data; speech/file/error events are pushed
            # by their own emit sites.
            for name, ag in self.agents.items():
                mood = getattr(ag, "mood", None)
                mood_str = (
                    mood.value if mood is not None and hasattr(mood, "value") else str(mood or "")
                )
                if mood_str:
                    self._anomaly_detector.record_mood(name, mood_str, self._round)
            anomalies = self._anomaly_detector.tick(self._round)
            for anomaly in anomalies:
                await record_anomaly(anomaly)
        except Exception:
            logger.exception("[anomaly] tick failed; continuing")

    async def _maybe_compact_memoirs(self) -> None:
        """Periodic memoir compaction across all known characters (#3)."""
        every = getattr(settings, "memoir_compact_every_rounds", 0)
        if not every or self._round - self._memoir_last_round < every:
            return
        self._memoir_last_round = self._round
        try:
            from autonoma.memory.memoir import compact_memoir, should_compact

            for name, ag in self.agents.items():
                uid = self.registry.resolve_name(name) if self.registry else None
                if not uid:
                    continue
                if not await should_compact(uid):
                    continue
                client = getattr(ag, "_llm_client", None) or getattr(ag, "llm_client", None)
                if client is None:
                    continue
                await compact_memoir(uid, client)
        except Exception:
            logger.exception("[memoir] periodic compaction failed; continuing")

    async def _ghost_appearances_2026(self) -> None:
        """5%-per-round chance to summon a retired character (#2)."""
        if not getattr(settings, "retirement_enabled", False):
            return
        try:
            from autonoma.world.retirement import summon_ghost_for_round

            ghost = await summon_ghost_for_round(
                self._round,
                list(self.agents.keys()),
                random.Random(hash(("ghost", self._round))),
            )
            if ghost is None:
                return
            await bus.emit(
                "ghost.cameo",
                round_number=self._round,
                character_uuid=ghost.character_uuid,
                name=ghost.name,
                kind=ghost.kind,
                memoir=ghost.memoir_text[:240],
            )
        except Exception:
            logger.exception("[ghost] cameo summon failed; continuing")

    async def _run_loop(
        self,
        project: ProjectState,
        max_rounds: int,
        recorder: Any,
    ) -> ProjectState:
        await bus.emit("swarm.started", max_rounds=max_rounds)
        logger.info(
            f"[Swarm] Starting run '{project.name}' "
            f"(max_rounds={max_rounds}, tasks={len(project.tasks)}, "
            f"agents={len(self.agents)})"
        )
        exit_reason = "unknown"

        while self._running and self._round < max_rounds:
            self._round += 1

            # Budget enforcement: consult the policy strategy before
            # spending another round's worth of LLM calls. ``soft_warn``
            # emits an event and continues; ``hard_stop`` ends the run
            # cleanly so partial work is still committed; ``off`` skips
            # the check entirely. Token totals come from each agent's
            # rough char-based estimator (see BaseAgent._decide).
            total_tokens = sum(a.total_tokens for a in self.agents.values())
            budget_fn = _strategy_lookup("budget.enforcement", self.policy.budget.enforcement)
            verdict = budget_fn(total_tokens, self.policy.budget.tokens_per_run)
            if verdict == "warn":
                await bus.emit(
                    "swarm.budget_warn",
                    round=self._round,
                    tokens_used=total_tokens,
                    cap=self.policy.budget.tokens_per_run,
                )
            elif verdict == "stop":
                logger.info(
                    "[Swarm] budget cap reached at round %d (used=%d cap=%d) — stopping",
                    self._round,
                    total_tokens,
                    self.policy.budget.tokens_per_run,
                )
                await bus.emit(
                    "swarm.budget_stop",
                    round=self._round,
                    tokens_used=total_tokens,
                    cap=self.policy.budget.tokens_per_run,
                )
                exit_reason = "budget_exceeded"
                self._round -= 1  # this round didn't actually run
                break

            # Dollar view of the same budget: list-price spend so far and
            # the prompt-cache hit rate, published every round; hard stop
            # at ``settings.swarm_budget_usd``.
            cost = self.cost_summary()
            await bus.emit("swarm.cost", round=self._round, **cost)
            cap_usd = float(settings.swarm_budget_usd or 0.0)
            if cap_usd > 0 and cost["total_usd"] >= cap_usd:
                logger.info(
                    "[Swarm] dollar cap reached at round %d ($%.4f >= $%.2f) — stopping",
                    self._round,
                    cost["total_usd"],
                    cap_usd,
                )
                await bus.emit(
                    "swarm.budget_stop",
                    round=self._round,
                    tokens_used=total_tokens,
                    cap=self.policy.budget.tokens_per_run,
                    cost_usd=cost["total_usd"],
                    cap_usd=cap_usd,
                )
                exit_reason = "budget_usd_exceeded"
                self._round -= 1
                break

            # Update round number on all agents
            for agent in self.agents.values():
                agent._round_number = self._round

            # Reset per-round TTS char budget so this round's agents
            # each get a fair share of synthesis credits.
            if settings.tts_enabled:
                from autonoma.tts_worker import get_default_worker

                get_default_worker().reset_round_budget()

            # ── Tick World Clock ──
            clock_changes = self.world_clock.tick(self._round)
            if clock_changes:
                await bus.emit("world.clock", **clock_changes, sky=self.world_clock.sky_line)

            # Apply weather mood modifier
            mood_mod = self.world_clock.get_mood_modifier()
            if mood_mod:
                for agent in self.agents.values():
                    if random.random() < 0.3:  # 30% chance weather affects mood
                        agent.mood = mood_mod

            # Build relationship data for frontend
            relationships = []
            for (a, b), rel in self.relationships._graph.items():
                if rel.familiarity > 0:
                    relationships.append({"from": a, "to": b, "trust": rel.trust})

            await bus.emit(
                "swarm.round",
                round=self._round,
                max_rounds=max_rounds,
                sky=self.world_clock.sky_line,
                relationships=relationships,
            )

            # ── Fortune Cookies (dawn) ──
            if self.world_clock.time_of_day.value == "dawn":
                await self._distribute_fortune_cookies()

            # ── World Event Check ──
            agent_names = [n for n in self.agents if n != "Director"]
            world_event = self.world_events.maybe_generate(self._round, agent_names)
            if world_event:
                await self._apply_world_event(world_event)

            # ── Boss Fight Check ──
            await self._check_boss_fight(agent_names)

            # Director goes first
            try:
                director_result = await asyncio.wait_for(
                    self.director.think_and_act(project),
                    timeout=AGENT_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                logger.warning("[Swarm] Director timed out")
                director_result = {"action": "timeout"}

            exit_fn = _strategy_lookup("loop.exit_condition", self.policy.loop.exit_condition)
            should_exit, reason = exit_fn(project, director_result.get("action"))
            if should_exit:
                exit_reason = reason
                logger.info(
                    f"[Swarm] exit_condition={self.policy.loop.exit_condition} "
                    f"triggered at round {self._round} (reason={reason})"
                )
                break

            # All other agents act concurrently with individual timeouts.
            # Skip any agent currently in post-recovery cooldown so the
            # swarm doesn't keep hammering a struggling LLM path.
            other_agents = [
                a
                for name, a in self.agents.items()
                if name != "Director" and not self._agent_in_cooldown(name)
            ]
            if other_agents:
                tasks = [
                    asyncio.wait_for(
                        agent.think_and_act(project),
                        timeout=AGENT_TIMEOUT_SECONDS,
                    )
                    for agent in other_agents
                ]
                results = await asyncio.gather(*tasks, return_exceptions=True)

                # Log agent results and update relationships
                for agent, result in zip(other_agents, results):
                    if isinstance(result, Exception):
                        logger.warning(f"[Swarm] Agent '{agent.name}' error: {result}")
                        agent.stats.errors += 1
                        await bus.emit(
                            "agent.error",
                            agent=agent.name,
                            error=str(result),
                        )
                        # Ghost creation on 3+ errors
                        if agent.stats.errors >= 3 and agent.name not in [
                            g.name for g in self.ghost_realm.ghosts
                        ]:
                            self._create_ghost(agent, "errors")
                    elif isinstance(result, dict):
                        # Track relationships from actions
                        self._track_relationships(agent, result)
                        # Check fortune cookie fulfillment
                        action = result.get("action", "")
                        await self._check_fortune(agent.name, action)
                        # Check quest completion
                        self._check_quests(agent, result)

            # Route messages (only new ones)
            self._route_messages(project)

            # ── Gossip spread between agents ──
            self._spread_gossip()

            # ── Love Letters / Hate Mail ──
            self._check_letters()

            # ── Trading Post (every 4 rounds) ──
            if self._round % 4 == 0 and self._round > 0:
                self._auto_trades()

            # ── Guild formation check (every 5 rounds) ──
            if self._round % 5 == 0 and self._round > 0:
                await self._check_guild_formation()

            # ── Campfire ritual (every 7 rounds) ──
            if self._round % 7 == 0 and self._round > 0:
                await self._run_campfire()

            # ── Dreams at night ──
            if self.world_clock.is_night:
                await self._generate_dreams()

            # ── Ghost appearances ──
            await self._ghost_appearances()

            # ── Quest expiry check ──
            expired = self.quest_board.expire_quests(self._round)
            for q in expired:
                await bus.emit("quest.expired", agent=q.assigned_to, quest=q.title)

            # ── Assign new quests ──
            if self._round % 3 == 0:
                self._assign_quests()

            # ── Update leaderboard & check achievements ──
            self._update_world_stats()

            # Move agents toward interaction targets
            self._animate_movement(project)

            # Tick animations
            self._tick_animations()
            # 2026-05 feature pack — anomaly tick. Detector is opt-in;
            # when disabled the call is a no-op.
            await self._anomaly_tick()
            # Periodic memoir compaction (#3). Cheap when nothing's
            # eligible — just runs the should_compact query.
            await self._maybe_compact_memoirs()
            # Fan out mood changes accumulated since the previous tick
            # (direct ``agent.mood = …`` assignments don't self-emit).
            await self._emit_mood_changes()
            # Spread mood contagion: agents whose mood changed this tick may
            # influence nearby agents.
            await self._apply_mood_contagion()

            if recorder is not None:
                recorder.checkpoint(self._round, project)

            should_exit, reason = exit_fn(project, None)
            if should_exit:
                # Narrate project completion before breaking. The existing
                # narration only fires on the completed-flag path so we
                # guard the call accordingly.
                if project.completed:
                    agent_names = list(self.agents.keys())
                    self.narrative.narrate_project_complete(
                        project.description or "the project",
                        agent_names,
                        self._round,
                    )
                exit_reason = reason
                logger.info(
                    f"[Swarm] exit_condition={self.policy.loop.exit_condition} "
                    f"end-of-round exit (reason={reason})"
                )
                break

            await asyncio.sleep(0.1)

        if exit_reason == "unknown":
            if not self._running:
                exit_reason = "stopped_externally"
            elif self._round >= max_rounds:
                exit_reason = "max_rounds_reached"

        # Stash exit_reason where run()'s finally-block persister can see it.
        self._last_exit_reason = exit_reason
        self._running = False

        # Only treat the project as completed when ALL tasks are DONE. This
        # prevents the UI's "프로젝트 완료!" banner from firing after a
        # timeout or external stop where tasks remain unfinished.
        all_tasks_done = bool(project.tasks) and all(
            t.status == TaskStatus.DONE for t in project.tasks
        )
        if not all_tasks_done and project.completed:
            logger.warning(
                f"[Swarm] Clearing stale project.completed=True flag "
                f"(exit_reason={exit_reason}, tasks_done="
                f"{sum(1 for t in project.tasks if t.status == TaskStatus.DONE)}/"
                f"{len(project.tasks)})"
            )
            project.completed = False
        elif all_tasks_done:
            project.completed = True

        # ── Terminal-state diagnostic ──────────────────────────────────────
        # Captures exactly why the run ended and what state the tasks were in.
        # Critical for debugging runs that finish with incomplete tasks.
        status_counts: dict[str, int] = {s.value: 0 for s in TaskStatus}
        for t in project.tasks:
            status_counts[t.status.value] = status_counts.get(t.status.value, 0) + 1
        unfinished = [t for t in project.tasks if t.status != TaskStatus.DONE]

        logger.info(
            f"[Swarm] Run ended: reason={exit_reason}, round={self._round}/{max_rounds}, "
            f"project.completed={project.completed}, "
            f"tasks(total={len(project.tasks)}, done={status_counts.get('done', 0)}, "
            f"open={status_counts.get('open', 0)}, assigned={status_counts.get('assigned', 0)}, "
            f"in_progress={status_counts.get('in_progress', 0)}, "
            f"blocked={status_counts.get('blocked', 0)}, review={status_counts.get('review', 0)}), "
            f"files={len(project.files)}, agents={len(self.agents)}"
        )
        for t in unfinished:
            logger.warning(
                f"[Swarm] Unfinished task '{t.title}' "
                f"status={t.status.value} assigned_to={t.assigned_to or '(none)'} "
                f"depends_on={t.depends_on or '[]'} artifacts={t.artifacts or '[]'}"
            )
        for name, agent in self.agents.items():
            if name == "Director":
                continue
            errs = getattr(agent.stats, "errors", 0)
            if errs:
                logger.warning(
                    f"[Swarm] Agent '{name}' finished with errors={errs} "
                    f"files_created={agent.stats.files_created} "
                    f"tasks_completed={agent.stats.tasks_completed}"
                )

        await bus.emit(
            "swarm.diagnostic",
            exit_reason=exit_reason,
            rounds=self._round,
            max_rounds=max_rounds,
            task_status_counts=status_counts,
            unfinished_tasks=[
                {
                    "title": t.title,
                    "status": t.status.value,
                    "assigned_to": t.assigned_to or "",
                }
                for t in unfinished
            ],
        )

        # Collect total token usage
        total_tokens = sum(a.total_tokens for a in self.agents.values())

        # Director synthesizes a Korean final answer for the user.
        try:
            final_answer = await self.director.synthesize_final_answer(project)
        except Exception as e:
            logger.warning(f"[Swarm] Final answer synthesis failed: {e}")
            final_answer = ""
        project.final_answer = final_answer

        # Final leaderboard + epilogue + multiverse report
        epilogue = self.narrative.render_epilogue()
        leaderboard_text = self.leaderboard.render()
        multiverse_report = self.multiverse.get_what_if_report()
        graveyard = self.ghost_realm.get_graveyard()

        # Distinguish real completion from timeout / external stop so the
        # frontend can render an appropriate banner. ``incomplete_reason`` is
        # only populated when completed=False and mirrors the exit_reason the
        # loop produced (max_rounds_reached, stopped_externally, etc.).
        incomplete_reason = "" if project.completed else exit_reason
        await bus.emit(
            "swarm.finished",
            rounds=self._round,
            completed=project.completed,
            incomplete_reason=incomplete_reason,
            files=len(project.files),
            total_tokens=total_tokens,
            final_answer=final_answer,
            epilogue=epilogue,
            leaderboard=leaderboard_text,
            multiverse=multiverse_report,
            graveyard=graveyard,
        )

        # Managed Agents dreams: consolidate each character's sessions
        # into its memory store, off the critical path.
        self._schedule_dreams()
        return project

    def stop(self) -> None:
        self._running = False

    # ── Feature 27: Graceful Agent Shutdown ───────────────────────────

    async def cancel_agent(self, name: str, reason: str = "shutdown") -> None:
        """Cancel a specific agent and emit an agent.cancelled bus event."""
        agent = self.agents.get(name)
        if agent is None:
            logger.warning(f"[Swarm] cancel_agent: no agent named '{name}'")
            return
        agent.cancel(reason)
        await bus.emit("agent.cancelled", agent=name, reason=reason)
        logger.info(f"[Swarm] Agent '{name}' cancelled: {reason}")

    async def graceful_shutdown(self, timeout_rounds: int = 2) -> None:
        """Cancel all agents and wait for their current rounds to complete (or timeout).

        Cancels every agent (including the Director), stops the swarm loop,
        then waits up to ``timeout_rounds * 0.1s`` for in-flight tasks to drain.
        """
        logger.info(f"[Swarm] Graceful shutdown initiated (timeout_rounds={timeout_rounds})")
        # Cancel all agents
        for name, agent in self.agents.items():
            agent.cancel("graceful_shutdown")
            await bus.emit("agent.cancelled", agent=name, reason="graceful_shutdown")

        # Signal the run loop to stop
        self._running = False

        # Wait proportional to timeout_rounds (each round is ~0.1s sleep)
        wait_seconds = timeout_rounds * 0.1
        await asyncio.sleep(wait_seconds)
        logger.info(f"[Swarm] Graceful shutdown complete after {wait_seconds}s wait")

    def cost_summary(self) -> dict[str, Any]:
        """List-price spend and prompt-cache hit rate across all agents."""
        agents = list(self.agents.values())
        total = sum(float(getattr(a, "total_cost_usd", 0.0) or 0.0) for a in agents)
        prompt = sum(int(getattr(a, "prompt_tokens", 0) or 0) for a in agents)
        cached = sum(int(getattr(a, "cache_read_tokens", 0) or 0) for a in agents)
        unpriced = sum(int(getattr(a, "_unpriced_calls", 0) or 0) for a in agents)
        return {
            "total_usd": round(total, 6),
            "cache_hit_ratio": round(cached / prompt, 4) if prompt else 0.0,
            "prompt_tokens": prompt,
            "cache_read_tokens": cached,
            "unpriced_calls": unpriced,
            "by_agent": {
                a.name: round(float(getattr(a, "total_cost_usd", 0.0) or 0.0), 6) for a in agents
            },
        }

    def _schedule_dreams(self) -> None:
        if not settings.managed_dreams_enabled:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(self._run_dreams())

    async def _run_dreams(self) -> None:
        from autonoma.managed import client as managed_client
        from autonoma.managed import dreams, registry

        if not managed_client.is_configured():
            return
        client = managed_client.get_client()
        for name, agent in list(self.agents.items()):
            ids = list(getattr(agent, "managed_session_ids", []) or [])
            uid = getattr(agent, "character_uuid", "") or ""
            if not ids or not uid:
                continue
            try:
                store_id = await registry.ensure_memory_store(client, uid, name)
                await bus.emit("dream.started", agent=name, sessions=len(ids))
                dream = await dreams.run_dream(client, memory_store_id=store_id, session_ids=ids)
                await bus.emit(
                    "dream.finished",
                    agent=name,
                    status=str(getattr(dream, "status", "")),
                    dream_id=str(getattr(dream, "id", "")),
                )
            except Exception:
                logger.exception(f"[Swarm] dream failed for {name}")

    def _schedule_signature_gestures(self, agent: AutonomousAgent) -> None:
        if not settings.gesture_gen_enabled:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.create_task(self._generate_signature_gestures(agent))

    async def _generate_signature_gestures(self, agent: AutonomousAgent) -> None:
        from autonoma.agents.base import MOOD_EMOTE
        from autonoma.gestures import service as gesture_service
        from autonoma.gestures.choreographer import CharacterContext
        from autonoma.llm import create_llm_client, llm_config_from_settings

        try:
            cfg = self._llm_config or llm_config_from_settings()
            client = create_llm_client(cfg) if cfg.api_key or cfg.provider == "vllm" else None
            model = settings.gesture_gen_model or cfg.resolved_worker_model()
            bones = agent.bones
            ctx = CharacterContext(
                name=agent.name,
                role=agent.persona.role,
                species=bones.species if bones else "",
                traits=[t.value for t in bones.traits] if bones else [],
                catchphrase=bones.catchphrase if bones else "",
                rarity=bones.rarity if bones else "",
                mood=agent.mood.value,
            )
            for kind, value in gesture_service.signature_triggers(agent.mood.value, MOOD_EMOTE):
                await gesture_service.ensure_gesture(
                    agent_name=agent.name,
                    kind=kind,
                    value=value,
                    ctx=ctx,
                    client=client,
                    model=model,
                    character_uuid=getattr(agent, "character_uuid", "") or "",
                )
        except Exception:
            logger.exception(f"[Swarm] signature gesture generation failed for {agent.name}")

    def add_viewer_hint(self, viewer_name: str, text: str) -> bool:
        """Forward a sanitized spectator hint to the Director's advisory buffer.

        Returns True when the hint was queued. Returns False if the
        Director isn't registered yet (swarm is mid-init or torn down)
        so the WS layer can still surface the broadcast event without
        pretending the Director consumed it.
        """
        director = self.agents.get("Director")
        if director is None:
            return False
        add = getattr(director, "add_viewer_hint", None)
        if add is None:
            return False
        add(viewer_name, text)
        # The Director's own round loop is rule-based (no LLM call), so
        # the hint only reaches a model through the workers: queue it on
        # every worker as an operator note, delivered as a mid-conversation
        # ``role: system`` message on their next decision.
        note = f"{viewer_name or 'viewer'}: {text}"
        for name, agent in self.agents.items():
            if name == "Director":
                continue
            receive = getattr(agent, "receive_operator_note", None)
            if receive is not None:
                receive(note)
        return True

    async def inject_human_message(
        self,
        text: str,
        target: str | None = None,
    ) -> bool:
        """Deliver a human feedback message into an agent's inbox mid-run.

        When ``target`` is None the message is routed to the Director (general
        feedback). When ``target`` names an existing agent the message is
        delivered directly to that agent so the user can give specific
        instructions to individual characters.

        Returns True if the message was delivered.
        """
        # Guard: don't queue feedback into an inbox no one will read.
        # Without this, messages sent before run() / after stop() pile up in
        # the recipient's inbox and are silently dropped on next run init.
        if not self._running:
            logger.warning(
                f"[Swarm] inject_human_message dropped: swarm is not running "
                f"(target={target or 'Director'}, text_preview={text[:60]!r})"
            )
            return False

        recipient_name = target or "Director"
        recipient = self.agents.get(recipient_name)
        if recipient is None:
            # Fall back to the Director if the requested target is unknown.
            recipient = self.agents.get("Director")
            if recipient is None:
                return False
            recipient_name = "Director"

        msg = AgentMessage(
            sender="human",
            recipient=recipient_name,
            msg_type=MessageType.CHAT,
            content=f"[HUMAN FEEDBACK] {text}",
            data={"kind": "feedback", "source": "human"},
        )
        recipient.receive_message(msg)
        # Mark as already routed so the swarm router does not re-deliver it.
        self._routed_message_ids.add(msg.id)

        await bus.emit("human.feedback", text=text, recipient=recipient_name)
        return True

    def spawn_agent(
        self,
        name: str,
        role: str,
        skills: list[str],
        emoji: str = "🤖",
        color: str = "cyan",
    ) -> AutonomousAgent | None:
        """Dynamically create and register a new agent."""
        if name in self.agents:
            return self.agents[name]

        if len(self.agents) >= settings.max_agents:
            logger.warning(
                f"[Swarm] Cannot spawn '{name}': max agents ({settings.max_agents}) reached"
            )
            return None

        # Match role to a harness for capability enforcement
        harness = get_harness(role)

        persona = AgentPersona(
            name=name,
            emoji=emoji,
            role=role,
            skills=skills or harness.default_skills,
            color=color,
        )
        agent = AutonomousAgent(
            persona,
            harness=harness,
            llm_config=self._llm_config,
            policy=self.policy,
        )

        # Assign spawn position
        idx = len(self.agents) - 1  # -1 for Director
        if idx < len(SPAWN_POSITIONS):
            agent.position = SPAWN_POSITIONS[idx]
        else:
            agent.position = Position(
                x=random.randint(5, 70),
                y=random.randint(3, 12),
            )

        self.agents[name] = agent
        # Prime the mood watcher so the first tick after spawn doesn't
        # mistake this agent's starting mood for a fresh transition and
        # emit a spurious ``agent.mood`` before the UI has even learned
        # about the spawn.
        current_mood = getattr(agent, "mood", None)
        if current_mood is not None:
            self._last_moods[name] = current_mood

        # Self-authored signature moves (autonoma.gestures) — best effort,
        # off the spawn path; the stage uses hand-written gestures until
        # ``gesture.generated`` arrives.
        self._schedule_signature_gestures(agent)

        # Narrate the spawn
        if agent.bones:
            self.narrative.narrate_spawn(
                name,
                agent.bones.species,
                role,
                agent.bones.rarity,
                self._round,
            )

        logger.info(
            "[Swarm] spawned agent name=%s role=%s skills=%d (total=%d)",
            name,
            role,
            len(persona.skills),
            len(self.agents),
        )
        return agent

    # ── World Event Application ────────────────────────────────────────

    async def _apply_world_event(self, event) -> None:
        """Apply a world event's effects to the swarm."""
        await bus.emit(
            "world.event",
            event_type=event.event_type.value,
            title=event.title,
            description=event.description,
            round=event.round_number,
        )

        # Narrate the event
        from autonoma.world import NarrativeEvent

        self.narrative._add(
            NarrativeEvent.WORLD_EVENT,
            f"{event.title} — {event.description}",
            event.round_number,
            event.affects or [],
        )

        if event.event_type == WorldEventType.MORALE_BOOST:
            for agent in self.agents.values():
                await agent._set_mood(Mood.HAPPY)
                agent.memory.remember("Team morale boost!", "observation", self._round)
            event.resolved = True

        elif event.event_type == WorldEventType.COFFEE_BREAK:
            for agent in self.agents.values():
                await agent._set_mood(Mood.RELAXED)
                agent.stats.add_xp(5)
            event.resolved = True

        elif event.event_type == WorldEventType.INSPIRATION:
            if event.affects:
                target = self.agents.get(event.affects[0])
                if target:
                    target.stats.add_xp(25)
                    await target._set_mood(Mood.EXCITED)
                    target.memory.remember(
                        "Flash of inspiration! Bonus XP!", "success", self._round
                    )
            event.resolved = True

        elif event.event_type == WorldEventType.CHALLENGE:
            for agent in self.agents.values():
                await agent._set_mood(Mood.DETERMINED)
            event.resolved = True

        elif event.event_type == WorldEventType.THUNDERSTORM:
            for agent in self.agents.values():
                if agent.bones and agent.bones.stats.get("patience", 5) < 4:
                    await agent._set_mood(Mood.FRUSTRATED)
                else:
                    await agent._set_mood(Mood.WORRIED)
                agent.memory.remember("A thunderstorm struck!", "observation", self._round)
            event.resolved = True

        elif event.event_type == WorldEventType.LUCKY_STAR:
            for agent in self.agents.values():
                agent.stats.add_xp(10)
                await agent._set_mood(Mood.HAPPY)
            event.resolved = True

        elif event.event_type == WorldEventType.MENTORSHIP:
            agents_by_level = sorted(
                [(n, a) for n, a in self.agents.items() if n != "Director"],
                key=lambda x: x[1].stats.level,
            )
            if len(agents_by_level) >= 2:
                mentor_name, mentor = agents_by_level[-1]
                apprentice_name, apprentice = agents_by_level[0]
                apprentice.stats.add_xp(20)
                self.relationships.record(mentor_name, apprentice_name, "mentored", positive=True)
                self.relationships.record(
                    apprentice_name, mentor_name, "learned from", positive=True
                )
            event.resolved = True

        elif event.event_type == WorldEventType.TREASURE_FOUND:
            if event.affects:
                target = self.agents.get(event.affects[0])
                if target:
                    target.stats.add_xp(50)
                    await target._set_mood(Mood.EXCITED)
            event.resolved = True

        elif event.event_type == WorldEventType.FRIENDSHIP_DAY:
            for (frm, to), rel in self.relationships._graph.items():
                if rel.familiarity > 0:
                    rel.record_interaction("Friendship Day boost!", positive=True)
            for agent in self.agents.values():
                await agent._set_mood(Mood.HAPPY)
            event.resolved = True

        else:
            event.resolved = True

    # ── Relationship Tracking ──────────────────────────────────────────

    def _track_relationships(self, agent: AutonomousAgent, result: dict) -> None:
        """Update relationship graph based on agent actions + gossip observations."""
        action = result.get("action", "")

        if action == "send_message":
            target = result.get("to", "")
            if target and target != "all" and target in self.agents:
                self.relationships.record(agent.name, target, "sent message", positive=True)

        elif action == "complete_task":
            self.relationships.record("Director", agent.name, "completed task", positive=True)
            # Gossip: others observe the completion
            for other_name in self.agents:
                if other_name != agent.name and other_name != "Director":
                    self.gossip.observe(
                        other_name,
                        agent.name,
                        "completed a task",
                        "positive",
                        self._round,
                    )
            # Narrative
            species = agent.bones.species if agent.bones else "agent"
            task_title = result.get("task_id", "a task")
            self.narrative.narrate_task_complete(agent.name, task_title, species, self._round)

        elif action == "request_help":
            self.relationships.record(agent.name, "Director", "asked for help", positive=True)

        elif action == "create_file":
            # Positive gossip for creating files
            for other_name in self.agents:
                if other_name != agent.name:
                    self.gossip.observe(
                        other_name,
                        agent.name,
                        "created a file",
                        "positive",
                        self._round,
                    )

    # ── Agent Movement ─────────────────────────────────────────────────

    def _animate_movement(self, project: ProjectState) -> None:
        """Set movement targets based on agent interactions."""
        for agent in self.agents.values():
            # Move toward the agent you're talking to
            if agent.state.value == "talking" and agent.speech:
                # Find the last message recipient
                for msg in reversed(project.messages[-5:]):
                    if msg.sender == agent.name and msg.recipient in self.agents:
                        target = self.agents[msg.recipient]
                        agent.target_position = Position(
                            x=max(0, target.position.x - 5),
                            y=target.position.y,
                        )
                        break

            # Move to celebrate near Director when done
            elif agent.state.value == "celebrating":
                agent.target_position = Position(
                    x=self.director.position.x + random.randint(-8, 8),
                    y=self.director.position.y + 3,
                )

    # ── Message Routing ────────────────────────────────────────────────

    # Channel → role keyword mappings for group routing (Feature 19).
    CHANNEL_ROLES: dict[str, list[str]] = {
        "api-team": ["backend", "api", "server"],
        "frontend": ["frontend", "ui", "design"],
        "docs": ["writer", "documentation"],
    }

    def _resolve_channel_recipients(self, channel: str) -> list[str]:
        """Return agent names whose role matches the channel's keywords.

        Falls back to all non-Director agents when no agents match so
        the message is never silently dropped.
        """
        keywords = self.CHANNEL_ROLES.get(channel, [])
        matched = [
            name
            for name, agent in self.agents.items()
            if name != "Director" and any(kw in agent.persona.role.lower() for kw in keywords)
        ]
        if not matched:
            # Fallback to broadcast — no registered agent speaks this channel.
            matched = [n for n in self.agents if n != "Director"]
        return matched

    def _route_messages(self, project: ProjectState) -> None:
        """Deliver only new (unrouted) messages to agent inboxes.

        Recipient selection is delegated to the registered
        ``routing.strategy`` implementation; the swarm just hands the
        chosen agents the message.

        When ``msg.channel`` is set, the message is additionally fanned
        out to all agents whose role matches the channel's keywords,
        regardless of the normal routing strategy.
        """
        strategy = _strategy_lookup("routing.strategy", self.policy.routing.strategy)
        agent_names = list(self.agents.keys())
        for msg in project.messages:
            if msg.id in self._routed_message_ids:
                continue
            self._routed_message_ids.add(msg.id)
            delivered = False

            # Channel routing takes precedence over normal strategy when set.
            channel = getattr(msg, "channel", None)
            if channel and channel != "all":
                recipients = self._resolve_channel_recipients(channel)
            else:
                recipients = list(strategy(msg, agent_names, self._routing_state))

            for name in recipients:
                agent = self.agents.get(name)
                if agent is not None:
                    agent.receive_message(msg)
                    delivered = True

            # Warn when a targeted message (not "all") finds no recipient.
            # "all" broadcasts are expected to be delivered to all current
            # agents so a miss there is not actionable at the routing layer.
            recipient = getattr(msg, "recipient", None)
            if not delivered and recipient and recipient != "all":
                logger.warning(
                    f"[Swarm] Message from {msg.sender} to '{recipient}' was not "
                    f"delivered — no matching agent found. "
                    f"Known agents: {list(self.agents.keys())}"
                )

    def _tick_animations(self) -> None:
        for agent in self.agents.values():
            agent.tick_speech()
            agent.tick_movement()

    async def _emit_mood_changes(self) -> None:
        """Emit ``agent.mood`` for any agent whose mood has shifted since
        the last tick.

        Many code paths in this file set ``agent.mood = Mood.X`` directly
        (campfire warmth, boss damage, level-up, message routing, ...).
        Watching once per tick picks up all of them uniformly without
        having to refactor every call site through an async helper.
        """
        prev = self._last_moods
        for name, agent in self.agents.items():
            current_mood = getattr(agent, "mood", None)
            if current_mood is None:
                continue
            last = prev.get(name)
            if last is not current_mood:
                prev[name] = current_mood
                # Skip the very first observation (connection snapshot
                # already carries the initial mood); only fire on change.
                if last is not None:
                    await bus.emit(
                        "agent.mood",
                        agent=name,
                        mood=current_mood.value,
                    )

    async def _apply_mood_contagion(self) -> None:
        """Spread mood changes from agents that changed mood this tick.

        For each agent whose mood changed (tracked in ``_last_moods``),
        apply ``apply_mood_contagion`` to potentially affect nearby agents.
        Only moods with non-zero contagion strength produce any effect.
        """
        all_agents = list(self.agents.values())
        # Collect agents whose mood was recently set (present in _last_moods)
        # and apply contagion from each changed mood.
        for name, agent in self.agents.items():
            current_mood = getattr(agent, "mood", None)
            if current_mood is None:
                continue
            affected = apply_mood_contagion(
                source_mood=current_mood,
                agents=all_agents,
                source_agent_name=name,
                rng=random.Random(),
            )
            if not affected:
                continue
            affected_names = []
            for target_name, new_mood in affected:
                target = self.agents.get(target_name)
                if target is not None:
                    await target._set_mood(new_mood)
                    affected_names.append(target_name)
            if affected_names:
                await bus.emit(
                    "mood.contagion",
                    source_agent=name,
                    mood=current_mood.value,
                    affected_agents=affected_names,
                )

    async def _on_spawn_request(
        self,
        requester: str = "",
        name: str = "Worker",
        role: str = "general",
        skills: list[str] | None = None,
        emoji: str = "🤖",
        color: str = "cyan",
        **_: Any,
    ) -> None:
        # Whole handler wrapped in try/except: the event bus uses
        # ``gather(return_exceptions=True)`` so any uncaught failure here
        # would leave the requester without an ``agent.spawn_failed`` signal
        # and the Director would loop forever waiting for a peer that never
        # materializes.
        try:
            # Approval + spawn must be atomic: otherwise two concurrent
            # requests can both observe the same roster length, both pass
            # ``approve_fn``, and both slip past ``spawn_agent``'s own
            # ``len(self.agents) >= settings.max_agents`` guard if the
            # approval policy cares about agent *names* rather than count.
            async with self._spawn_lock:
                approve_fn = _strategy_lookup(
                    "spawn.approval_mode", self.policy.spawn.approval_mode
                )
                approved, reason = approve_fn(requester, list(self.agents.keys()))
                if not approved:
                    logger.info(f"[Swarm] {reason}")
                    await bus.emit(
                        "agent.spawn_failed",
                        name=name,
                        reason="not_approved",
                        detail=reason,
                        requester=requester,
                    )
                    return

                agent = self.spawn_agent(
                    name=name,
                    role=role,
                    skills=skills or ["coding"],
                    emoji=emoji,
                    color=color,
                )

                if agent is None:
                    await bus.emit(
                        "agent.spawn_failed",
                        name=name,
                        reason="max_agents_reached",
                        requester=requester,
                    )
                    return

            # The roster mutation is safely past us; the rest of the work
            # (hydration + announcement + relationship seed) can happen
            # outside the lock so other pending spawn requests aren't held
            # up by a slow registry read.
            await self._hydrate_agent(agent)
            await bus.emit(
                "agent.spawned",
                name=name,
                role=role,
                emoji=emoji,
                requester=requester,
            )
            # Initial relationship: spawner trusts the spawned agent
            self.relationships.record(requester, name, "spawned agent", positive=True)
        except Exception as exc:
            # Log with traceback at ERROR so the failure mode is visible in
            # logs, then emit spawn_failed so whatever is waiting on this
            # spawn learns about it and can move on.
            logger.error(
                "[Swarm] _on_spawn_request crashed for requester=%s name=%s",
                requester,
                name,
                exc_info=exc,
            )
            try:
                await bus.emit(
                    "agent.spawn_failed",
                    name=name,
                    reason="handler_exception",
                    detail=f"{type(exc).__name__}: {exc}"[:200],
                    requester=requester,
                )
            except Exception:  # pragma: no cover — last-ditch
                logger.exception(
                    "[Swarm] failed to emit agent.spawn_failed for name=%s requester=%s",
                    name,
                    requester,
                )

    async def _on_recovery_needed(
        self,
        agent: str = "",
        pattern: str = "",
        **_: Any,
    ) -> None:
        """React to an agent signalling it can't make progress.

        ``base.py`` emits ``agent.recovery_needed`` after a sliding window
        of 5+ parse failures. Previously nothing subscribed: the LLM would
        keep getting hammered at full tilt on the next round and the window
        would never recover. This handler forces a cool-off so the round
        loop can skip the struggling agent long enough for the error window
        to drain.
        """
        if not agent:
            return
        cooldown_seconds = 20.0  # ~3-4 rounds at default tick rate
        try:
            loop = asyncio.get_running_loop()
            now = loop.time()
        except RuntimeError:
            now = 0.0
        self._agent_cooldown_until[agent] = now + cooldown_seconds
        logger.warning(
            "[Swarm] agent.recovery_needed for %s (pattern=%s) — cooldown %.0fs",
            agent,
            pattern,
            cooldown_seconds,
        )
        try:
            await bus.emit(
                "agent.cooldown_applied",
                agent=agent,
                pattern=pattern,
                seconds=cooldown_seconds,
            )
        except Exception as exc:  # pragma: no cover — best-effort announcement
            swallowed(logger, "agent.cooldown_applied announcement", exc)

    def _agent_in_cooldown(self, name: str) -> bool:
        """Return True if this agent should skip its turn this round."""
        until = self._agent_cooldown_until.get(name)
        if until is None:
            return False
        try:
            now = asyncio.get_running_loop().time()
        except RuntimeError:
            return False
        if now >= until:
            self._agent_cooldown_until.pop(name, None)
            return False
        return True

    # ── Gossip Spreading ──────────────────────────────────────────────

    def _spread_gossip(self) -> None:
        """Each round, agents spread gossip to nearby agents."""
        agent_names = [n for n in self.agents if n != "Director"]
        for name in agent_names:
            # Pick a random other agent to gossip with
            others = [n for n in agent_names if n != name]
            if others:
                listener = random.choice(others)
                shared = self.gossip.spread(name, listener, max_items=1)
                if shared:
                    self.agents[name].stats.gossip_shared += len(shared)

    # ── Guild Formation ───────────────────────────────────────────────

    async def _check_guild_formation(self) -> None:
        """Auto-form guilds from strong relationships."""
        agent_names = [n for n in self.agents if n != "Director"]
        formed = self.guilds.auto_form_guilds(agent_names, self.relationships, self._round)
        for guild in formed:
            members = list(guild.members.keys())
            self.narrative.narrate_guild_formed(guild.name, members, self._round)
            await bus.emit(
                "guild.formed",
                name=guild.name,
                members=members,
                synergy=guild.synergy_bonus,
                round=self._round,
            )

    # ── Campfire Ritual ───────────────────────────────────────────────

    async def _run_campfire(self) -> None:
        """Run the campfire ritual where agents share stories."""
        agent_names = [n for n in self.agents if n != "Director"]
        if not agent_names:
            return

        self.campfire.gather()
        stories_told = 0

        for name in agent_names:
            agent = self.agents[name]
            # Each agent with lessons shares one
            lessons = [m for m in agent.memory.private if m.memory_type == "lesson"]
            if lessons:
                lesson = lessons[-1]
                listeners = [n for n in agent_names if n != name]
                story = self.campfire.tell_story(
                    teller=name,
                    title=f"{name}'s lesson",
                    content=lesson.text,
                    moral=lesson.text[:50],
                    listeners=listeners,
                    round_number=self._round,
                )
                stories_told += 1
                agent.stats.campfire_stories += 1

                # Distribute as hindsight notes to listeners
                for listener_name in listeners:
                    listener = self.agents.get(listener_name)
                    if listener:
                        listener.memory.add_hindsight(
                            title=f"From {name}'s campfire story",
                            lesson=lesson.text[:100],
                            keywords=["campfire", name.lower()],
                            source_agent=name,
                            round_number=self._round,
                        )

        if stories_told > 0:
            self.narrative.narrate_campfire(stories_told, agent_names, self._round)
            await bus.emit("campfire.complete", stories=stories_told, round=self._round)

        self.campfire.dismiss()

    # ── World Stats Update ────────────────────────────────────────────

    def _update_world_stats(self) -> None:
        """Update leaderboard, check achievements and evolution."""
        # Mirror per-character XP into ``character_run_xp`` so the
        # Viewer Fantasy Draft scoreboard survives a swarm crash/restart.
        # Fire-and-forget: a DB blip here mustn't take down the round
        # loop. Uses the same create_task pattern as the achievement
        # emit further down.
        self._persist_run_xp_snapshot()

        for name, agent in self.agents.items():
            if name == "Director":
                continue

            agent.stats.rounds_active += 1

            # Check achievements
            # Note: check_achievements() guards against double-earning via the
            # `ach_id not in stats.achievements` check inside it, so calling it
            # from both here and _check_and_emit_achievements() is safe — the
            # second call will return an empty list for already-earned achievements.
            newly_earned = check_achievements(agent.stats, agent_name=name)
            for ach_id in newly_earned:
                from autonoma.world import ACHIEVEMENTS as ACH

                title = ACH[ach_id]["title"]
                self.narrative.narrate_achievement(name, title, self._round)
                logger.info(f"[Achievement] {name} earned '{title}'")
                # Emit achievement event for the frontend using create_task so we
                # can fire-and-forget from this sync method without blocking.
                try:
                    loop = asyncio.get_event_loop()
                    if loop.is_running():
                        loop.create_task(
                            bus.emit(
                                "achievement.earned", agent=name, achievement_id=ach_id, title=title
                            )
                        )
                except Exception as _exc:
                    logger.warning(f"[Achievement] Could not emit event for '{title}': {_exc}")

            # Check evolution
            if agent.bones:
                old_species = agent.bones.species
                evolved_species, evolved_emoji = agent.bones.get_evolved_form(agent.stats.level)
                if evolved_species != old_species and not hasattr(agent, "_last_evolved_species"):
                    self.narrative.narrate_evolution(
                        name, old_species, evolved_species, self._round
                    )
                    agent._last_evolved_species = evolved_species
                    logger.info(f"[Evolution] {name}: {old_species} -> {evolved_species}")
                elif evolved_species != getattr(agent, "_last_evolved_species", old_species):
                    self.narrative.narrate_evolution(
                        name,
                        getattr(agent, "_last_evolved_species", old_species),
                        evolved_species,
                        self._round,
                    )
                    agent._last_evolved_species = evolved_species

            # Update leaderboard
            if agent.bones:
                self.leaderboard.update(
                    name,
                    agent.stats,
                    agent.bones,
                    self.relationships,
                    self.gossip,
                    self.debate_arena,
                )

        # Decay all relationship trust values slightly each round so that
        # long-inactive pairs drift toward 0 over time.
        self.relationships.decay_all()

    def _persist_run_xp_snapshot(self) -> None:
        """Mirror each character's ``total_xp_earned`` into ``character_run_xp``.

        Called from :meth:`_update_world_stats` on every round tick. The
        Viewer Fantasy Draft scoreboard reads from this table so its
        scores survive a swarm crash/restart (in-memory ``AgentStats``
        is reset on restart; this row is not).

        Fire-and-forget — the round loop must not stall or fail on DB
        contention. Without a running event loop (sync test paths) we
        simply skip; ``finish_project`` will still flush at run end.
        """
        from autonoma.context import current_session_id

        sid = current_session_id.get(None)
        if not sid:
            return
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            return
        if not loop.is_running():
            return

        # Snapshot inside the sync caller so the coroutine sees a stable
        # view even if agents mutate while it's awaited.
        snapshot: list[tuple[int, str, int]] = []
        for name, agent in self.agents.items():
            if name == "Director":
                continue
            uid = getattr(agent, "character_uuid", "") or ""
            if not uid:
                continue
            stats = getattr(agent, "stats", None)
            if stats is None:
                continue
            try:
                xp = int(getattr(stats, "total_xp_earned", 0) or 0)
            except (TypeError, ValueError):
                xp = 0
            snapshot.append((int(sid), str(uid), xp))
        if not snapshot:
            return

        async def _flush() -> None:
            # Import inside the coroutine to avoid pulling DB modules
            # into module-load order for the sync swarm path.
            from autonoma.draft import upsert_character_run_xp

            for s, u, x in snapshot:
                try:
                    await upsert_character_run_xp(s, u, x)
                except Exception as exc:  # pragma: no cover — defensive
                    logger.warning("[draft] character_run_xp upsert failed for %s: %s", u, exc)

        try:
            loop.create_task(_flush())
        except Exception as exc:  # pragma: no cover — defensive
            logger.warning("[draft] could not schedule run-xp persist: %s", exc)

    # ── Fortune Cookies ───────────────────────────────────────────────

    async def _distribute_fortune_cookies(self) -> None:
        """Give fortune cookies at dawn."""
        for name in list(self.agents.keys()):
            if name == "Director":
                continue
            cookie = self.fortune_jar.give_cookie(name, self._round)
            if cookie:
                await bus.emit("fortune.given", agent=name, fortune=cookie.fortune)
                self.agents[name].memory.remember(
                    f"🥠 Fortune: {cookie.fortune}",
                    "observation",
                    self._round,
                )

    async def pickup_fortune_cookie(self, agent_name: str) -> None:
        """Handle the physical pickup of a fortune cookie on the stage."""
        cookie = self.fortune_jar.open_cookie(agent_name)
        if cookie is None:
            return
        agent = self.agents.get(agent_name)
        if agent is None:
            return
        agent.stats.add_xp(5)
        await agent._set_mood(Mood.EXCITED)
        agent.memory.remember(
            f"🥠 Opened fortune cookie: {cookie.fortune}",
            "observation",
            self._round,
        )
        logger.info(f"[Fortune] {agent_name} picked up cookie: {cookie.fortune}")
        await bus.emit(
            "fortune.pickup",
            agent=agent_name,
            fortune=cookie.fortune,
            bonus_xp=5,
            condition=cookie.condition,
        )
        await bus.emit(
            "agent.speech",
            agent=agent_name,
            text=cookie.fortune,
            mood="excited",
        )
        await bus.emit(
            "agent.emote",
            agent=agent_name,
            icon="🥠",
            ttl_ms=2500,
        )

    async def _check_fortune(self, agent_name: str, action: str) -> None:
        """Check if an action fulfills a fortune cookie."""
        cookie = self.fortune_jar.check_fulfillment(agent_name, action)
        if cookie:
            agent = self.agents.get(agent_name)
            if agent:
                agent.stats.add_xp(cookie.bonus_xp)
                await agent._set_mood(Mood.EXCITED)
                agent.memory.remember(
                    f"Fortune fulfilled! +{cookie.bonus_xp}XP!",
                    "success",
                    self._round,
                )
                self.quest_board.check_completion(agent_name, "fortune_fulfilled", self._round)
                logger.info(f"[Fortune] {agent_name} fulfilled: {cookie.fortune}")
                # Surface the fulfilment so the frontend can "pop" the cookie
                # sprite on the stage and award a sparkle VFX.
                await bus.emit(
                    "fortune.fulfilled",
                    agent=agent_name,
                    fortune=cookie.fortune,
                    bonus_xp=cookie.bonus_xp,
                )

    # ── Dreams ────────────────────────────────────────────────────────

    async def _generate_dreams(self) -> None:
        """Generate dreams for agents during the night phase."""
        for name, agent in self.agents.items():
            if name == "Director":
                continue
            if random.random() > 0.5:  # 50% chance of dreaming
                continue

            friends = self.relationships.get_friends(name, threshold=0.5)
            species = agent.bones.species if agent.bones else "agent"

            dream = self.dreams.generate_dream(
                agent_name=name,
                species=species,
                memories=agent.memory.private,
                mood=agent.mood,
                relationships=friends,
                round_number=self._round,
            )

            # Apply dream effects
            if dream.bonus_xp:
                xp = int(dream.bonus_xp * self.world_clock.get_xp_modifier())
                agent.stats.add_xp(xp)
            if dream.bonus_mood:
                agent.mood = dream.bonus_mood

            agent.memory.remember(f"💤 Dream: {dream.content[:60]}", "observation", self._round)

            # Diary entry
            if hasattr(agent, "diary") and agent.diary:
                agent.diary.write(
                    "dream_reflection",
                    agent.mood,
                    self._round,
                    weather=self.world_clock.weather.value,
                    time_of_day="night",
                    dream=dream.content[:40],
                )

            # Check quest: prophetic dream
            if dream.dream_type == "prophetic":
                self.quest_board.check_completion(name, "prophetic_dream", self._round)

            await bus.emit(
                "agent.dream",
                agent=name,
                dream=dream.content[:60],
                dream_type=dream.dream_type,
            )

    # ── Boss Fight ────────────────────────────────────────────────────

    async def _check_boss_fight(self, agent_names: list[str]) -> None:
        """Check for boss spawning and handle combat."""
        # Check if existing boss escaped
        if self.boss_arena.check_escape(self._round):
            boss = self.boss_arena.current_boss
            if boss:
                await bus.emit("boss.escaped", name=boss.name)
                self.multiverse.record_branch(
                    self._round,
                    f"Boss {boss.name} escaped!",
                    "Boss got away",
                    "We defeated the boss",
                    "boss_defeated",
                )
                # Phase 4-C: a wipe is just a raid that didn't finish.
                await self._finalize_raid(base_xp=0, defeated=False)

        # Try spawning a new boss
        if agent_names:
            avg_level = sum(
                self.agents[n].stats.level for n in agent_names if n in self.agents
            ) // max(1, len(agent_names))

            boss = self.boss_arena.maybe_spawn_boss(
                self._round, avg_level, agent_count=len(agent_names)
            )
            if boss:
                # Boss always appears at the centre of the War Room (the
                # middle HQ room). Percent-space coords the frontend Stage
                # uses directly.
                await bus.emit(
                    "boss.appeared",
                    name=boss.name,
                    species=boss.species,
                    level=boss.level,
                    hp=boss.max_hp,
                    max_hp=boss.max_hp,
                    x=52.0,
                    y=54.0,
                )
                self.narrative._add(
                    __import__(
                        "autonoma.world", fromlist=["NarrativeEvent"]
                    ).NarrativeEvent.WORLD_EVENT,
                    f"☠ BOSS APPEARED: {boss.name} the {boss.species}! ☠",
                    self._round,
                    [],
                    dramatic_weight=4,
                )
                # Phase 4-C: kick off a guild raid if any guild qualifies.
                await self._maybe_start_raid(boss)

        # Agents attack current boss
        if self.boss_arena.current_boss and self.boss_arena.current_boss.phase.value == "fighting":
            boss = self.boss_arena.current_boss
            for name in agent_names:
                agent = self.agents.get(name)
                if agent and agent.bones:
                    hp_before = boss.hp
                    result = self.boss_arena.agent_attack(
                        name,
                        agent.bones.stats,
                        agent.stats.level,
                    )
                    if result:
                        damage = max(0, hp_before - boss.hp)
                        await bus.emit(
                            "boss.damage",
                            agent=name,
                            message=result,
                            damage=damage,
                            hp=boss.hp,
                            max_hp=boss.max_hp,
                        )
                        # Mirror this hit into the active raid so the
                        # contribution log + reward split reflect the
                        # real fight. Non-guild members are simply not
                        # part of any raid; their hits land on the
                        # boss but don't move the raid HP bar.
                        self._mirror_to_raid(name, damage)

            # Check if boss was defeated
            if self.boss_arena.current_boss.phase.value == "defeated":
                boss = self.boss_arena.current_boss
                xp_reward = boss.drops.get("xp", 50)
                # Apply scaled rewards computed from the boss's HP difficulty.
                scaled_rewards = self.boss_arena.get_defeat_rewards()
                bonus_xp = scaled_rewards.get("xp_bonus", 0)
                for name in agent_names:
                    agent = self.agents.get(name)
                    if agent:
                        agent.stats.add_xp(xp_reward + bonus_xp)
                        await agent._set_mood(Mood.EXCITED)
                # Resolve every agent who actually dealt damage to this
                # boss into their persistent character_uuid so the custom
                # achievement evaluator can scope counters precisely
                # instead of fanning out across every alive character.
                # Falls back to the final-attacker if attackers tracking
                # is empty (e.g. boss died from a non-attack code path).
                attacker_names = list(boss.attackers.keys())
                if not attacker_names:
                    # Last-resort: if we somehow defeated a boss without
                    # any tracked attackers, treat the agents in this
                    # round as the participants — better than nothing.
                    attacker_names = list(agent_names)
                attacker_uuids: list[str] = []
                seen: set[str] = set()
                for n in attacker_names:
                    a = self.agents.get(n)
                    uid = getattr(a, "character_uuid", None) if a else None
                    if uid and uid not in seen:
                        seen.add(uid)
                        attacker_uuids.append(uid)
                await bus.emit(
                    "boss.defeated",
                    name=boss.name,
                    xp_reward=xp_reward + bonus_xp,
                    rarity_boost=scaled_rewards.get("rarity_boost", 0.0),
                    character_uuids=attacker_uuids,
                )
                # Phase 4-C: settle the raid and award guild bonus XP.
                await self._finalize_raid(
                    base_xp=xp_reward + bonus_xp,
                    defeated=True,
                )
                self.multiverse.record_branch(
                    self._round,
                    f"Defeated {boss.name}!",
                    "Team victory!",
                    "Boss escaped",
                    "boss_defeated",
                )
                # Check quest
                if self.world_clock.weather.value == "stormy":
                    for name in agent_names:
                        self.quest_board.check_completion(name, "task_in_storm", self._round)

    # ── Guild raids (Phase 4-C) ───────────────────────────────────────

    async def _maybe_start_raid(self, boss) -> None:
        """Pick the highest-synergy active guild and open a raid for it.

        We require at least 2 members so the synergy bonus has any
        meaning, and recompute synergy fresh against the current
        relationship graph in case the cached value drifted since the
        guild was formed.
        """
        if not self.guilds.guilds:
            return
        candidates = []
        for name, guild in self.guilds.guilds.items():
            if guild.size < 2:
                continue
            synergy = guild.calculate_synergy(self.relationships)
            candidates.append((synergy, name, guild))
        if not candidates:
            return
        candidates.sort(reverse=True)
        synergy, guild_name, guild = candidates[0]

        try:
            raid = self.raid_arena.start(
                guild_name=guild_name,
                boss_name=boss.name,
                boss_max_hp=boss.max_hp,
                synergy_bonus=synergy,
                current_round=self._round,
            )
        except RuntimeError:
            # A raid is already active — don't double-start. Can happen
            # if a previous boss escaped without us tearing down
            # cleanly; the next boss will get its own raid on
            # successful tick.
            return
        await bus.emit(
            "raid.started",
            raid_id=raid.raid_id,
            guild=raid.guild_name,
            boss=raid.boss_name,
            boss_max_hp=raid.boss_max_hp,
            synergy_bonus=raid.synergy_bonus,
            members=list(guild.members.keys()),
            deadline_round=raid.deadline_round,
        )

    def _mirror_to_raid(self, agent_name: str, damage: int) -> None:
        """Record an attack into the active raid if the attacker is
        in the raiding guild. Non-members are silently ignored — they
        still hit the boss via ``boss_arena``, but their hits don't
        feed the raid contribution log.
        """
        raid = self.raid_arena.active
        if raid is None or damage <= 0:
            return
        guild = self.guilds.guilds.get(raid.guild_name)
        if guild is None or agent_name not in guild.members:
            return
        # ``record`` (not ``attribute``) keeps the raid's HP bar in
        # lockstep with the actual boss fight — the synergy bonus is
        # awarded later as a separate XP pool in ``_finalize_raid``.
        raid.record(agent_name, damage)

    async def _finalize_raid(self, *, base_xp: int, defeated: bool) -> None:
        """Settle the active raid: distribute bonus XP on victory,
        emit a wipe event on a loss. Idempotent — calling without an
        active raid is a no-op.
        """
        raid = self.raid_arena.active
        if raid is None:
            return
        # Distribute a guild-only bonus on top of the per-agent reward
        # everyone already received from boss_arena. The bonus scales
        # with synergy so a tight guild gets meaningfully more than a
        # loose one — exactly the Phase 4-C selling point.
        if defeated and base_xp > 0 and raid.contributions:
            bonus_pool = int(base_xp * raid.synergy_bonus)
            split = raid.reward_split(bonus_pool) if bonus_pool > 0 else {}
            for agent_name, bonus in split.items():
                agent = self.agents.get(agent_name)
                if agent is None or bonus <= 0:
                    continue
                agent.stats.add_xp(bonus)
            await bus.emit(
                "raid.victory",
                raid_id=raid.raid_id,
                guild=raid.guild_name,
                bonus_pool=bonus_pool,
                split=split,
                contributions={c.agent: c.damage for c in raid.contributions},
            )
        elif not defeated:
            await bus.emit(
                "raid.wiped",
                raid_id=raid.raid_id,
                guild=raid.guild_name,
                damage_dealt=raid.damage_taken,
                damage_pct=raid.damage_pct,
            )
        # Drain the active slot so the next boss gets a fresh raid.
        self.raid_arena.tick(self._round + 1)

    # ── Love Letters & Hate Mail ──────────────────────────────────────

    def _check_letters(self) -> None:
        """Auto-send letters based on relationship changes."""
        for (frm, to), rel in self.relationships._graph.items():
            if rel.familiarity < 2:
                continue
            frm_agent = self.agents.get(frm)
            if not frm_agent or not frm_agent.bones:
                continue
            letter = self.post_office.check_and_send(
                frm,
                to,
                rel.trust,
                frm_agent.bones.species,
                self._round,
            )
            if letter:
                logger.info(f"[Letter] {letter}")

    # ── Trading Post ──────────────────────────────────────────────────

    def _auto_trades(self) -> None:
        """Auto-propose trades between high-trust agents."""
        agent_names = [n for n in self.agents if n != "Director"]
        for name in agent_names:
            agent = self.agents[name]
            if not agent.bones:
                continue
            friends = self.relationships.get_friends(name, threshold=0.6)
            for friend in friends[:1]:
                friend_agent = self.agents.get(friend)
                if not friend_agent or not friend_agent.bones:
                    continue
                trade = self.trading_post.auto_trade(
                    name,
                    friend,
                    agent.bones.stats,
                    friend_agent.bones.stats,
                    self.relationships.get(name, friend).trust,
                    self._round,
                )
                if trade:
                    logger.info(f"[Trade] {trade}")

    # ── Ghost System ──────────────────────────────────────────────────

    def _create_ghost(self, agent: AutonomousAgent, cause: str) -> None:
        """Turn a fallen agent into a ghost."""
        species = agent.bones.species if agent.bones else "unknown"
        emoji = agent.bones.species_emoji if agent.bones else "👻"
        memories = [m.text for m in agent.memory.private[-5:]]
        self.ghost_realm.create_ghost(
            agent.name,
            species,
            emoji,
            cause,
            self._round,
            memories,
        )
        logger.info(f"[Ghost] {agent.name} became a ghost ({cause})")
        # Schedule a small funeral so survivors who knew the deceased
        # speak a brief eulogy. Fire-and-forget — we never want a death
        # bookkeeping path to block on the bus.
        try:
            asyncio.create_task(self._hold_funeral(agent.name))
        except RuntimeError:
            # No running loop (e.g. unit-test path that calls
            # _create_ghost outside an event loop). The caller can
            # still test the eulogy logic via _hold_funeral directly.
            pass

        # Record the death for the persistent graveyard. We capture the
        # agent's last-known private memory as their will so the character's
        # final words travel into future runs (per design spec).
        uid = getattr(agent, "character_uuid", None)
        last_thought = agent.memory.private[-1].text if agent.memory.private else ""
        epitaph = (
            f"{agent.name} the {species} — fell at R{self._round} to {cause}. "
            f"Last thought: {last_thought[:140]}"
            if last_thought
            else f"{agent.name} the {species} — fell at R{self._round} to {cause}."
        )
        self._deaths.append(
            {
                "character_uuid": uid,
                "name": agent.name,
                "round": self._round,
                "cause": cause,
                "epitaph": epitaph,
            }
        )
        if last_thought:
            self._wills.append(
                {
                    "character_uuid": uid,
                    "name": agent.name,
                    "text": last_thought,
                }
            )

    async def _hold_funeral(self, deceased_name: str) -> None:
        """Have the deceased's closest survivors deliver brief eulogies.

        We pull trust scores from the existing relationship graph rather
        than scoring inline — the graph is already what drives the rest
        of the social fabric, and using it here keeps "who counts as
        close" consistent with friend lists, gossip, etc.
        """
        from autonoma.dialogue_style import funeral_lines

        # Build the (survivor, trust) list. We only look at relationships
        # where the survivor has a positive bond *toward* the deceased
        # (frm = survivor, to = deceased) — eulogies are first-person.
        candidates: list[tuple[str, float]] = []
        for frm, to, rel in self.relationships.get_all_pairs():
            if to != deceased_name:
                continue
            if frm not in self.agents or frm == deceased_name:
                continue
            candidates.append((frm, rel.trust))

        lines = funeral_lines(deceased_name=deceased_name, survivors=candidates)
        if not lines:
            return

        # Mark the moment with a world event so the UI can dim/spotlight
        # if it wants to. Done first so the eulogy speech reads in the
        # right context order on the client.
        await bus.emit(
            "world.event",
            title=f"A funeral is held for {deceased_name}.",
        )
        for survivor_name, line in lines:
            survivor = self.agents.get(survivor_name)
            if survivor is None:
                continue
            try:
                await survivor._say(line, style="italic")
            except Exception as exc:  # pragma: no cover — defensive
                logger.debug("funeral line for %s failed: %s", survivor_name, exc)
            # Tiny gap so the lines don't all fire on the same frame —
            # gives the UI room to render speech bubbles in sequence.
            await asyncio.sleep(0.4)

    async def _ghost_appearances(self) -> None:
        """Let ghosts appear and share wisdom."""
        messages = self.ghost_realm.maybe_appear(self._round)
        for msg in messages:
            await bus.emit("ghost.appears", message=msg)

    # ── Quest System ──────────────────────────────────────────────────

    def _assign_quests(self) -> None:
        """Assign quests to agents who need them."""
        for name in self.agents:
            if name == "Director":
                continue
            quest = self.quest_board.assign_quest(name, self._round)
            if quest:
                logger.info(f"[Quest] {name} received: {quest.title}")

    def _check_quests(self, agent: AutonomousAgent, result: dict) -> None:
        """Check if agent action completes a quest."""
        action = result.get("action", "")
        condition_map = {
            "complete_task": "task_complete",
            "create_file": "create_file",
            "send_message": "send_message",
        }
        condition = condition_map.get(action)
        if condition:
            completed = self.quest_board.check_completion(agent.name, condition, self._round)
            for quest in completed:
                agent.stats.add_xp(quest.xp_reward)
                agent.mood = Mood.EXCITED
                logger.info(f"[Quest Complete] {agent.name}: {quest.title} (+{quest.xp_reward}XP)")
                # Record multiverse branch
                self.multiverse.record_branch(
                    self._round,
                    f"{agent.name} completed quest '{quest.title}'",
                    "Quest completed!",
                    "Quest was skipped",
                    "task_complete",
                )
