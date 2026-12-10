"""Boss encounters: the boss agent, HP/reward scaling and the arena."""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 17. Rival Boss Fight
# ═══════════════════════════════════════════════════════════════════════════════


class BossPhase(str, Enum):
    APPEARING = "appearing"
    FIGHTING = "fighting"
    DEFEATED = "defeated"
    ESCAPED = "escaped"


@dataclass
class BossAgent:
    """A rival boss that appears to challenge the team."""

    name: str
    species: str
    level: int
    hp: int
    max_hp: int
    attack_power: int
    phase: BossPhase = BossPhase.APPEARING
    round_appeared: int = 0
    damage_log: list[str] = field(default_factory=list)
    drops: dict[str, int] = field(default_factory=dict)  # reward on defeat
    # Names of every agent who dealt damage to this boss across its
    # lifetime. Insertion-ordered (dict-as-ordered-set) so the final
    # attacker is the last entry — useful when scoping custom
    # achievements to "agents who actually fought this boss" instead of
    # the legacy fan-out across every alive character.
    attackers: dict[str, int] = field(default_factory=dict)

    @staticmethod
    def generate(round_number: int, team_avg_level: int, rng: random.Random) -> BossAgent:
        """Generate a boss scaled to the team's level."""
        boss_species = rng.choice(["dragon", "kraken", "golem", "shadow", "phoenix"])
        boss_names = {
            "dragon": "Draco the Debugger",
            "kraken": "Krakode the Merge Monster",
            "golem": "Legacy Golem",
            "shadow": "Shadow of Tech Debt",
            "phoenix": "Phoenix of Refactor",
        }
        level = max(team_avg_level + 2, 3)
        hp = level * 30
        return BossAgent(
            name=boss_names[boss_species],
            species=boss_species,
            level=level,
            hp=hp,
            max_hp=hp,
            attack_power=level * 5,
            round_appeared=round_number,
            drops={"xp": level * 25, "achievement_points": 1},
        )

    def take_damage(self, agent_name: str, damage: int) -> str:
        """Boss takes damage from an agent's contribution."""
        self.hp = max(0, self.hp - damage)
        msg = f"{agent_name} dealt {damage} damage to {self.name}! ({self.hp}/{self.max_hp} HP)"
        self.damage_log.append(msg)
        # Insertion-ordered dedup of contributors so we can scope
        # boss.defeated achievement payloads to the agents who actually
        # fought, not every alive character on the map.
        if agent_name:
            self.attackers[agent_name] = self.attackers.get(agent_name, 0) + damage
        if self.hp <= 0:
            self.phase = BossPhase.DEFEATED
            msg += f" {self.name} is DEFEATED!"
        return msg

    @property
    def hp_bar(self) -> str:
        """Kawaii HP bar."""
        bar_width = 20
        filled = int((self.hp / self.max_hp) * bar_width) if self.max_hp > 0 else 0
        bar = "█" * filled + "░" * (bar_width - filled)
        return f"[{bar}] {self.hp}/{self.max_hp}"

    def get_boss_card(self) -> str:
        """Render a boss encounter card."""
        return (
            f"╔═══════════════════════════════════╗\n"
            f"║  ☠ BOSS ENCOUNTER! ☠              ║\n"
            f"║  {self.name:<33}║\n"
            f"║  Species: {self.species:<23}║\n"
            f"║  Level: {self.level:<25}║\n"
            f"║  HP: {self.hp_bar:<28}║\n"
            f"╚═══════════════════════════════════╝"
        )


def compute_boss_hp(agent_count: int, avg_level: float, base_hp: int = 100) -> int:
    """Compute scaled boss HP based on the current team size and average level.

    Formula: ``hp = base_hp + (agent_count * 20) + int(avg_level * 10)``.
    Capped at 500 to prevent runaway values.
    """
    hp = base_hp + (agent_count * 20) + int(avg_level * 10)
    return min(hp, 500)


def compute_boss_reward(hp: int) -> dict[str, Any]:
    """Return XP and rarity rewards scaled by boss HP.

    Harder boss (higher HP) → better reward.
    - ``xp_bonus`` = ``hp // 10``
    - ``rarity_boost`` = ``min(hp / 500, 0.5)``
    """
    return {
        "xp_bonus": hp // 10,
        "rarity_boost": min(hp / 500, 0.5),
    }


class BossArena:
    """Manages boss encounters."""

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self.current_boss: BossAgent | None = None
        self.defeated_bosses: list[BossAgent] = []
        self._boss_probability = 0.1
        self._min_round = 8

    def maybe_spawn_boss(
        self,
        round_number: int,
        team_avg_level: int,
        agent_count: int = 1,
    ) -> BossAgent | None:
        if self.current_boss and self.current_boss.phase in (
            BossPhase.APPEARING,
            BossPhase.FIGHTING,
        ):
            return None
        if round_number < self._min_round:
            return None
        if self._rng.random() > self._boss_probability:
            return None

        self.current_boss = BossAgent.generate(round_number, team_avg_level, self._rng)
        # Override the default level-based HP with the scaled value.
        scaled_hp = compute_boss_hp(agent_count, float(team_avg_level))
        self.current_boss.hp = scaled_hp
        self.current_boss.max_hp = scaled_hp
        self.current_boss.phase = BossPhase.FIGHTING
        return self.current_boss

    def agent_attack(
        self, agent_name: str, agent_stats: dict[str, int], agent_level: int
    ) -> str | None:
        """Agent contributes damage based on their stats."""
        if not self.current_boss or self.current_boss.phase != BossPhase.FIGHTING:
            return None

        # Damage based on agent stats + level
        base_damage = sum(agent_stats.values()) + agent_level * 3
        damage = max(1, base_damage + self._rng.randint(-5, 10))
        result = self.current_boss.take_damage(agent_name, damage)

        if self.current_boss.phase == BossPhase.DEFEATED:
            self.defeated_bosses.append(self.current_boss)

        return result

    def get_defeat_rewards(self) -> dict[str, Any]:
        """Return scaled rewards for the current (or most recently defeated) boss.

        Callers should distribute ``xp_bonus`` to all participating agents.
        """
        boss = self.current_boss
        if boss is None and self.defeated_bosses:
            boss = self.defeated_bosses[-1]
        if boss is None:
            return {"xp_bonus": 0, "rarity_boost": 0.0}
        return compute_boss_reward(boss.max_hp)

    def check_escape(self, round_number: int) -> bool:
        """Boss escapes if not defeated within 5 rounds."""
        if not self.current_boss or self.current_boss.phase != BossPhase.FIGHTING:
            return False
        if round_number - self.current_boss.round_appeared > 5:
            self.current_boss.phase = BossPhase.ESCAPED
            return True
        return False
