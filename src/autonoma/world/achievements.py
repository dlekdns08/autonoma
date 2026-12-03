"""Agent stats (XP, levels) and the tiered achievement system."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from autonoma.world._events import _fire_event

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 4. XP / Level / Evolution / Achievement System
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class AgentStats:
    xp: int = 0
    level: int = 1
    tasks_completed: int = 0
    files_created: int = 0
    messages_sent: int = 0
    reviews_done: int = 0
    help_given: int = 0
    help_received: int = 0
    errors: int = 0
    sandbox_runs: int = 0
    tokens_used: int = 0
    rounds_active: int = 0
    gossip_shared: int = 0
    debates_won: int = 0
    campfire_stories: int = 0
    achievements: list[str] = field(default_factory=list)

    @property
    def xp_to_next_level(self) -> int:
        return self.level * 50

    @property
    def total_xp_earned(self) -> int:
        """Total XP earned across all levels."""
        # Sum of all previous level thresholds + current XP
        return sum(i * 50 for i in range(1, self.level)) + self.xp

    def add_xp(self, amount: int) -> bool:
        """Add XP and return True if leveled up."""
        self.xp += amount
        if self.xp >= self.xp_to_next_level:
            self.xp -= self.xp_to_next_level
            self.level += 1
            return True
        return False

    @property
    def title(self) -> str:
        """Kawaii title based on level."""
        if self.level >= 15:
            return "Legendary Hero"
        elif self.level >= 10:
            return "Grand Master"
        elif self.level >= 7:
            return "Elite Agent"
        elif self.level >= 5:
            return "Veteran"
        elif self.level >= 3:
            return "Journeyman"
        else:
            return "Rookie"


# ── Achievement System (4 tiers: Bronze ☆, Silver ★, Gold ★★, Diamond ★★★) ──


class AchievementTier(str, Enum):
    BRONZE = "bronze"
    SILVER = "silver"
    GOLD = "gold"
    DIAMOND = "diamond"


ACHIEVEMENTS: dict[str, dict[str, Any]] = {
    # Bronze Tier ☆
    "first_blood": {
        "title": "First Blood ☆",
        "description": "Completed first task",
        "tier": AchievementTier.BRONZE,
        "xp_reward": 10,
        "check": lambda s: s.tasks_completed >= 1,
    },
    "hello_world": {
        "title": "Hello World ☆",
        "description": "Created first file",
        "tier": AchievementTier.BRONZE,
        "xp_reward": 10,
        "check": lambda s: s.files_created >= 1,
    },
    "chatty": {
        "title": "Chatty ☆",
        "description": "Sent first message",
        "tier": AchievementTier.BRONZE,
        "xp_reward": 5,
        "check": lambda s: s.messages_sent >= 1,
    },
    "oops": {
        "title": "Oops! ☆",
        "description": "Encountered first error",
        "tier": AchievementTier.BRONZE,
        "xp_reward": 5,
        "check": lambda s: s.errors >= 1,
    },
    # Silver Tier ★
    "prolific": {
        "title": "Prolific Writer ★",
        "description": "Created 5+ files",
        "tier": AchievementTier.SILVER,
        "xp_reward": 25,
        "check": lambda s: s.files_created >= 5,
    },
    "social_butterfly": {
        "title": "Social Butterfly ★",
        "description": "Sent 10+ messages",
        "tier": AchievementTier.SILVER,
        "xp_reward": 25,
        "check": lambda s: s.messages_sent >= 10,
    },
    "helper": {
        "title": "Helpful Friend ★",
        "description": "Helped 3+ teammates",
        "tier": AchievementTier.SILVER,
        "xp_reward": 25,
        "check": lambda s: s.help_given >= 3,
    },
    "storyteller": {
        "title": "Storyteller ★",
        "description": "Shared 3+ campfire stories",
        "tier": AchievementTier.SILVER,
        "xp_reward": 20,
        "check": lambda s: s.campfire_stories >= 3,
    },
    "gossip_queen": {
        "title": "Gossip Queen ★",
        "description": "Shared 5+ gossip items",
        "tier": AchievementTier.SILVER,
        "xp_reward": 20,
        "check": lambda s: s.gossip_shared >= 5,
    },
    "resilient": {
        "title": "Resilient Spirit ★",
        "description": "Recovered from 3+ errors and completed a task",
        "tier": AchievementTier.SILVER,
        "xp_reward": 30,
        "check": lambda s: s.errors >= 3 and s.tasks_completed >= 1,
    },
    # Gold Tier ★★
    "veteran": {
        "title": "Veteran Agent ★★",
        "description": "Reached level 5",
        "tier": AchievementTier.GOLD,
        "xp_reward": 50,
        "check": lambda s: s.level >= 5,
    },
    "perfectionist": {
        "title": "Perfectionist ★★",
        "description": "Completed 10+ tasks",
        "tier": AchievementTier.GOLD,
        "xp_reward": 50,
        "check": lambda s: s.tasks_completed >= 10,
    },
    "architect": {
        "title": "Architect ★★",
        "description": "Created 15+ files",
        "tier": AchievementTier.GOLD,
        "xp_reward": 50,
        "check": lambda s: s.files_created >= 15,
    },
    "debater": {
        "title": "Silver Tongue ★★",
        "description": "Won 3+ debates",
        "tier": AchievementTier.GOLD,
        "xp_reward": 40,
        "check": lambda s: s.debates_won >= 3,
    },
    # Diamond Tier ★★★
    "legendary": {
        "title": "Legendary ★★★",
        "description": "Reached level 10",
        "tier": AchievementTier.DIAMOND,
        "xp_reward": 100,
        "check": lambda s: s.level >= 10,
    },
    "polymath": {
        "title": "Polymath ★★★",
        "description": "Completed 20+ tasks and created 20+ files",
        "tier": AchievementTier.DIAMOND,
        "xp_reward": 100,
        "check": lambda s: s.tasks_completed >= 20 and s.files_created >= 20,
    },
    "beloved": {
        "title": "Beloved ★★★",
        "description": "Sent 30+ messages and helped 10+ teammates",
        "tier": AchievementTier.DIAMOND,
        "xp_reward": 100,
        "check": lambda s: s.messages_sent >= 30 and s.help_given >= 10,
    },
}


TIER_EMOJIS = {
    AchievementTier.BRONZE: "☆",
    AchievementTier.SILVER: "★",
    AchievementTier.GOLD: "★★",
    AchievementTier.DIAMOND: "★★★",
}


def get_tier_progress(stats: AgentStats) -> dict[str, dict[str, int]]:
    """Return earned vs. total achievement counts broken down by tier.

    Example return value::

        {
            "bronze":  {"total": 4, "earned": 3},
            "silver":  {"total": 6, "earned": 1},
            "gold":    {"total": 4, "earned": 0},
            "diamond": {"total": 3, "earned": 0},
        }
    """
    progress: dict[str, dict[str, int]] = {}
    for tier in AchievementTier:
        tier_achs = [aid for aid, a in ACHIEVEMENTS.items() if a.get("tier") == tier]
        earned = [aid for aid in tier_achs if aid in stats.achievements]
        progress[tier.value] = {"total": len(tier_achs), "earned": len(earned)}
    return progress


def check_achievements(stats: AgentStats, agent_name: str = "") -> list[str]:
    """Check which achievements are newly earned and award XP.

    Double-call safety: `stats.achievements` is mutated in-place before
    this function returns, so a subsequent call on the **same** stats
    object (e.g. from both _update_world_stats in swarm.py and
    _check_and_emit_achievements in base.py) will find each ach_id
    already present and skip it.  This prevents double-XP as long as
    both callers share the same AgentStats instance (which they do —
    agent.stats is a single object per agent).

    When ``agent_name`` is provided, emits ``achievement.tier_complete``
    if completing a newly-earned achievement finishes an entire tier.
    """
    newly_earned: list[str] = []
    for ach_id, ach in ACHIEVEMENTS.items():
        # Guard: skip achievements already recorded on this stats object.
        if ach_id not in stats.achievements and ach["check"](stats):
            stats.achievements.append(ach_id)
            newly_earned.append(ach_id)
            stats.add_xp(ach.get("xp_reward", 0))

    # After awarding all newly earned achievements, check whether any tier
    # was just completed for the first time and emit a tier_complete event.
    if agent_name and newly_earned:
        for tier in AchievementTier:
            tier_achs = [aid for aid, a in ACHIEVEMENTS.items() if a.get("tier") == tier]
            if not tier_achs:
                continue
            all_earned = all(aid in stats.achievements for aid in tier_achs)
            # Only fire when THIS call was the one that completed the tier
            # (i.e. at least one of the newly earned belongs to this tier).
            tier_newly = [aid for aid in newly_earned if ACHIEVEMENTS[aid].get("tier") == tier]
            if all_earned and tier_newly:
                _fire_event(
                    "achievement.tier_complete",
                    agent=agent_name,
                    tier=tier.value,
                    tier_achievements=tier_achs,
                )

    return newly_earned
