"""World System - the living ecosystem where agents exist.

A comprehensive world simulation powering the Autonoma agent swarm:
- Deterministic personality (species, stats, traits) from hash
- True two-layer memory (private experiences + team hindsight notes)
- Directional trust & relationship graph
- XP / leveling / evolution system
- 25+ achievements across 4 tiers
- Dynamic world events with chain reactions
- Guild formation with synergy bonuses
- Gossip network for social intelligence
- Campfire mechanic for collective knowledge sharing
- Conflict resolution through structured debate
- Reputation leaderboard
- Narrative engine for story generation

Ported patterns from Claude Code:
- Deterministic identity from hash (companion "bones" / mulberry32)
- Two-layer memory with private/team scope (memdir)
- Progress tracker as performance record (XP/stamina)
- Coordinator synthesis protocol (relationship dynamics)
- Hindsight notes as accumulated lore (Confucius Code Agent)
"""

from __future__ import annotations

# ── Layout ────────────────────────────────────────────────────────────
#
# This package is a facade: every class lives in a submodule and is
# re-exported here, so consumers keep writing
# ``from autonoma.world import Mood``.
#
#   personality.py   Mood, Trait, AgentBones, SPECIES, ...
#   environment.py   TimeOfDay, Season, Weather, WorldClock
#   inner_life.py    diaries and dreams
#   encounters.py    ghosts and the multiverse
#   relationships.py trust graph
#   memory.py        private memory + team hindsight notes
#   achievements.py  AgentStats and the achievement tiers
#   social.py        guilds, gossip, campfire, debates, leaderboard
#   narrative.py     story generation
#   world_events.py  world event queue and ledger
#   quest_board.py   in-world quests
#   economy.py       trading post
#   boss.py          boss encounters
#   post.py          letters and fortune cookies
#   _events.py       _fire_event (internal helper)
#
# Add new world systems as their own submodule and re-export them here.
from autonoma.world._events import _fire_event
from autonoma.world.achievements import (
    ACHIEVEMENTS,
    TIER_EMOJIS,
    AchievementTier,
    AgentStats,
    check_achievements,
    get_tier_progress,
)
from autonoma.world.boss import (
    BossAgent,
    BossArena,
    BossPhase,
    compute_boss_hp,
    compute_boss_reward,
)
from autonoma.world.economy import (
    Trade,
    TradingPost,
)
from autonoma.world.encounters import (
    ALTERNATE_OUTCOMES,
    GhostAgent,
    GhostRealm,
    MultiverseChoice,
    MultiverseEngine,
)
from autonoma.world.environment import (
    SEASON_EMOJIS,
    SEASON_WEATHER,
    TIME_EMOJIS,
    WEATHER_EMOJIS,
    Season,
    TimeOfDay,
    Weather,
    WorldClock,
)
from autonoma.world.inner_life import (
    DIARY_TEMPLATES,
    DREAM_ITEMS,
    DREAM_TEMPLATES,
    AgentDiary,
    DiaryEntry,
    Dream,
    DreamEngine,
)
from autonoma.world.memory import (
    AgentMemory,
    HindsightNote,
    MemoryEntry,
)
from autonoma.world.narrative import (
    NarrativeEngine,
    NarrativeEntry,
    NarrativeEvent,
)
from autonoma.world.personality import (
    CATCHPHRASES,
    EVOLVED_EMOJIS,
    EVOLVED_SPECIES,
    MOOD_CONTAGION_STRENGTH,
    SPECIES,
    SPECIES_EMOJIS,
    AgentBones,
    Mood,
    Trait,
    _mulberry32,
    apply_mood_contagion,
)
from autonoma.world.post import (
    CHALLENGE_TEMPLATES,
    FORTUNE_TEMPLATES,
    LOVE_TEMPLATES,
    RIVALRY_TEMPLATES,
    THANK_YOU_TEMPLATES,
    FortuneCookie,
    FortuneCookieJar,
    Letter,
    PostOffice,
)
from autonoma.world.quest_board import (
    QUEST_TEMPLATES,
    Quest,
    QuestBoard,
    QuestStatus,
)
from autonoma.world.relationships import (
    Relationship,
    RelationshipGraph,
)
from autonoma.world.social import (
    Campfire,
    CampfireStory,
    Debate,
    DebateArena,
    DebateOutcome,
    GossipItem,
    GossipNetwork,
    Guild,
    GuildRegistry,
    GuildRole,
    Leaderboard,
    ReputationScore,
)
from autonoma.world.world_events import (
    EVENT_TEMPLATES,
    WorldEvent,
    WorldEventLedger,
    WorldEventLedgerEntry,
    WorldEventQueue,
    WorldEventType,
)

__all__ = [
    "ACHIEVEMENTS",
    "ALTERNATE_OUTCOMES",
    "AchievementTier",
    "AgentBones",
    "AgentDiary",
    "AgentMemory",
    "AgentStats",
    "BossAgent",
    "BossArena",
    "BossPhase",
    "CATCHPHRASES",
    "CHALLENGE_TEMPLATES",
    "Campfire",
    "CampfireStory",
    "DIARY_TEMPLATES",
    "DREAM_ITEMS",
    "DREAM_TEMPLATES",
    "Debate",
    "DebateArena",
    "DebateOutcome",
    "DiaryEntry",
    "Dream",
    "DreamEngine",
    "EVENT_TEMPLATES",
    "EVOLVED_EMOJIS",
    "EVOLVED_SPECIES",
    "FORTUNE_TEMPLATES",
    "FortuneCookie",
    "FortuneCookieJar",
    "GhostAgent",
    "GhostRealm",
    "GossipItem",
    "GossipNetwork",
    "Guild",
    "GuildRegistry",
    "GuildRole",
    "HindsightNote",
    "LOVE_TEMPLATES",
    "Leaderboard",
    "Letter",
    "MOOD_CONTAGION_STRENGTH",
    "MemoryEntry",
    "Mood",
    "MultiverseChoice",
    "MultiverseEngine",
    "NarrativeEngine",
    "NarrativeEntry",
    "NarrativeEvent",
    "PostOffice",
    "QUEST_TEMPLATES",
    "Quest",
    "QuestBoard",
    "QuestStatus",
    "RIVALRY_TEMPLATES",
    "Relationship",
    "RelationshipGraph",
    "ReputationScore",
    "SEASON_EMOJIS",
    "SEASON_WEATHER",
    "SPECIES",
    "SPECIES_EMOJIS",
    "Season",
    "THANK_YOU_TEMPLATES",
    "TIER_EMOJIS",
    "TIME_EMOJIS",
    "TimeOfDay",
    "Trade",
    "TradingPost",
    "Trait",
    "WEATHER_EMOJIS",
    "Weather",
    "WorldClock",
    "WorldEvent",
    "WorldEventLedger",
    "WorldEventLedgerEntry",
    "WorldEventQueue",
    "WorldEventType",
    "_fire_event",
    "_mulberry32",
    "apply_mood_contagion",
    "check_achievements",
    "compute_boss_hp",
    "compute_boss_reward",
    "get_tier_progress",
]
