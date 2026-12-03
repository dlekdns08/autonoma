"""World mechanics for the swarm: the simulation that runs alongside the work.

Mood contagion, gossip, guilds, campfires, XP and achievements, fortune
cookies, dreams, boss fights and raids, letters, trades, ghosts and
quests. None of it decides what gets built; it reacts to what the agents
did each round and feeds the stage.

``AgentSwarm`` inherits this mixin. The methods moved here verbatim from
``agents/swarm.py`` and rely on the state ``AgentSwarm.__init__`` sets up.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import TYPE_CHECKING, Any

from autonoma.agents.base import AutonomousAgent
from autonoma.event_bus import bus
from autonoma.harness import (  # noqa: F401 — imports trigger @register
    loop_strategies as _loop_strategies,
)
from autonoma.world import (
    Mood,
    WorldEventType,
    apply_mood_contagion,
    check_achievements,
)

logger = logging.getLogger(__name__)


class WorldMechanicsMixin:
    """Methods of ``AgentSwarm`` that drive the world simulation."""

    if TYPE_CHECKING:
        # State lives on AgentSwarm; let the type checker resolve it lazily
        # instead of redeclaring every attribute here.
        def __getattr__(self, name: str) -> Any: ...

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
