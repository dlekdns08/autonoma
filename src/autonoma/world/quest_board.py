"""In-world quests agents pick up from the quest board."""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from enum import Enum

from autonoma.world._events import _fire_event

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 15. Random Quests / Side Missions
# ═══════════════════════════════════════════════════════════════════════════════


class QuestStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    EXPIRED = "expired"


@dataclass
class Quest:
    """A side mission for an agent to complete."""

    quest_id: str
    title: str
    description: str
    assigned_to: str
    condition: str  # What triggers completion
    xp_reward: int
    status: QuestStatus = QuestStatus.ACTIVE
    round_assigned: int = 0
    round_deadline: int = 0  # 0 = no deadline
    secret: bool = False  # Hidden achievement

    def __str__(self) -> str:
        icon = "🗡" if not self.secret else "🔮"
        status_icon = {"active": "◇", "completed": "◆", "expired": "✖"}
        return f"{icon}{status_icon.get(self.status.value, '?')} {self.title} (+{self.xp_reward}XP)"


QUEST_TEMPLATES = [
    {
        "id": "social_sprint",
        "title": "Social Sprint",
        "description": "Send 3 messages in one round!",
        "condition": "messages_in_round>=3",
        "xp": 30,
    },
    {
        "id": "night_owl",
        "title": "Night Owl",
        "description": "Complete a task during the night phase.",
        "condition": "task_at_night",
        "xp": 25,
    },
    {
        "id": "speed_demon",
        "title": "Speed Demon",
        "description": "Complete a task within 2 rounds of assignment.",
        "condition": "fast_task",
        "xp": 40,
    },
    {
        "id": "peacemaker",
        "title": "Peacemaker",
        "description": "Send a positive message to someone you've had a conflict with.",
        "condition": "reconcile",
        "xp": 35,
    },
    {
        "id": "campfire_star",
        "title": "Campfire Star",
        "description": "Tell a story at the campfire.",
        "condition": "tell_campfire_story",
        "xp": 20,
    },
    {
        "id": "gossip_master",
        "title": "Gossip Master",
        "description": "Share gossip with 3 different agents.",
        "condition": "gossip_spread>=3",
        "xp": 25,
    },
    {
        "id": "file_frenzy",
        "title": "File Frenzy",
        "description": "Create 3+ files in a single round.",
        "condition": "files_in_round>=3",
        "xp": 35,
    },
    {
        "id": "dreamer",
        "title": "Lucid Dreamer",
        "description": "Have a prophetic dream.",
        "condition": "prophetic_dream",
        "xp": 20,
        "secret": True,
    },
    {
        "id": "storm_worker",
        "title": "Storm Chaser",
        "description": "Complete a task during a thunderstorm.",
        "condition": "task_in_storm",
        "xp": 45,
        "secret": True,
    },
    {
        "id": "fortune_blessed",
        "title": "Fortune's Favorite",
        "description": "Fulfill a fortune cookie prediction.",
        "condition": "fortune_fulfilled",
        "xp": 50,
        "secret": True,
    },
]


class QuestBoard:
    """Manages active quests for all agents."""

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self.active_quests: dict[str, list[Quest]] = {}  # agent_name -> quests
        self.completed_quests: list[Quest] = []

    def assign_quest(self, agent_name: str, round_number: int) -> Quest | None:
        """Assign a random quest to an agent."""
        current = self.active_quests.get(agent_name, [])
        active = [q for q in current if q.status == QuestStatus.ACTIVE]
        if len(active) >= 2:  # Max 2 active quests
            return None

        # Pick a quest they haven't done
        completed_ids = {q.quest_id for q in self.completed_quests if q.assigned_to == agent_name}
        available = [t for t in QUEST_TEMPLATES if t["id"] not in completed_ids]
        if not available:
            return None

        template = self._rng.choice(available)
        quest = Quest(
            quest_id=template["id"],
            title=template["title"],
            description=template["description"],
            assigned_to=agent_name,
            condition=template["condition"],
            xp_reward=template["xp"],
            round_assigned=round_number,
            round_deadline=round_number + 10,
            secret=template.get("secret", False),
        )
        self.active_quests.setdefault(agent_name, []).append(quest)
        _fire_event(
            "quest.assigned",
            agent=agent_name,
            quest_id=quest.quest_id,
            title=quest.title,
            round=round_number,
        )
        return quest

    def check_completion(self, agent_name: str, condition: str, round_number: int) -> list[Quest]:
        """Check if any active quests match the given condition."""
        completed: list[Quest] = []
        for quest in self.active_quests.get(agent_name, []):
            if quest.status != QuestStatus.ACTIVE:
                continue
            if quest.condition == condition or condition.startswith(quest.condition.split(">=")[0]):
                quest.status = QuestStatus.COMPLETED
                self.completed_quests.append(quest)
                completed.append(quest)
                _fire_event(
                    "quest.completed",
                    agent=agent_name,
                    quest_id=quest.quest_id,
                    title=quest.title,
                    xp_reward=quest.xp_reward,
                    round=round_number,
                )
        return completed

    def expire_quests(self, round_number: int) -> list[Quest]:
        """Expire quests past their deadline."""
        expired: list[Quest] = []
        for quests in self.active_quests.values():
            for quest in quests:
                if (
                    quest.status == QuestStatus.ACTIVE
                    and quest.round_deadline > 0
                    and round_number > quest.round_deadline
                ):
                    quest.status = QuestStatus.EXPIRED
                    expired.append(quest)
        return expired

    def get_active_quests(self, agent_name: str) -> list[Quest]:
        return [q for q in self.active_quests.get(agent_name, []) if q.status == QuestStatus.ACTIVE]

    def get_board_display(self) -> str:
        """Kawaii quest board display."""
        lines = ["~*~ QUEST BOARD ~*~", ""]
        for agent_name, quests in self.active_quests.items():
            active = [q for q in quests if q.status == QuestStatus.ACTIVE]
            if active:
                lines.append(f"  {agent_name}:")
                for q in active:
                    lines.append(f"    {q}")
        if len(lines) == 2:
            lines.append("  (No active quests~)")
        return "\n".join(lines)
