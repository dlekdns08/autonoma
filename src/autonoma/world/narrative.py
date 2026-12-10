"""Narrative engine: turns swarm activity into story beats."""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from enum import Enum

from autonoma.world.social import Debate, DebateOutcome

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 10. Narrative Engine - story text generation
# ═══════════════════════════════════════════════════════════════════════════════


class NarrativeEvent(str, Enum):
    SPAWN = "spawn"
    TASK_COMPLETE = "task_complete"
    LEVEL_UP = "level_up"
    EVOLUTION = "evolution"
    ACHIEVEMENT = "achievement"
    GUILD_FORMED = "guild_formed"
    DEBATE = "debate"
    WORLD_EVENT = "world_event"
    CAMPFIRE = "campfire"
    PROJECT_COMPLETE = "project_complete"
    RELATIONSHIP_MILESTONE = "relationship_milestone"


@dataclass
class NarrativeEntry:
    """A story beat in the project's narrative."""

    event: NarrativeEvent
    text: str
    round_number: int
    agents_involved: list[str] = field(default_factory=list)
    dramatic_weight: int = 1  # 1-5 scale of narrative importance

    def __str__(self) -> str:
        return f"[R{self.round_number}] {self.text}"


class NarrativeEngine:
    """Generates narrative text for world events, creating a story from agent actions."""

    def __init__(self) -> None:
        self.chronicle: list[NarrativeEntry] = []

    def narrate_spawn(
        self, name: str, species: str, role: str, rarity: str, round_number: int
    ) -> str:
        rarity_text = {
            "legendary": f"A legendary {species} emerges! The ground trembles...",
            "rare": f"A rare {species} appears from the shadows~",
            "uncommon": f"An uncommon {species} joins the adventure!",
            "common": f"A {species} wanders into the scene.",
        }
        text = rarity_text.get(rarity, f"A {species} appears!")
        text += f" {name} the {role} has arrived!"
        self._add(
            NarrativeEvent.SPAWN,
            text,
            round_number,
            [name],
            dramatic_weight=2 if rarity in ("rare", "legendary") else 1,
        )
        return text

    def narrate_task_complete(
        self, agent: str, task_title: str, species: str, round_number: int
    ) -> str:
        templates = [
            f"{agent} the {species} triumphantly finishes '{task_title}'!",
            f"With a flourish, {agent} completes '{task_title}'~",
            f"'{task_title}' is done! {agent} wipes their brow.",
            f"{agent} proudly presents the finished '{task_title}'!",
        ]
        text = random.choice(templates)
        self._add(NarrativeEvent.TASK_COMPLETE, text, round_number, [agent])
        return text

    def narrate_level_up(self, agent: str, new_level: int, species: str, round_number: int) -> str:
        text = f"★ {agent} the {species} reached Level {new_level}! ★"
        if new_level >= 10:
            text += " The legends speak of this moment!"
        elif new_level >= 5:
            text += " A true veteran emerges~"
        self._add(NarrativeEvent.LEVEL_UP, text, round_number, [agent], dramatic_weight=2)
        return text

    def narrate_evolution(
        self, agent: str, old_species: str, new_species: str, round_number: int
    ) -> str:
        text = (
            f"~*~*~ EVOLUTION! ~*~*~ "
            f"{agent} the {old_species} evolves into a {new_species}! "
            f"A brilliant light fills the scene!"
        )
        self._add(NarrativeEvent.EVOLUTION, text, round_number, [agent], dramatic_weight=4)
        return text

    def narrate_achievement(self, agent: str, achievement_title: str, round_number: int) -> str:
        text = f"♪ Achievement Unlocked! {agent} earned '{achievement_title}' ♪"
        self._add(NarrativeEvent.ACHIEVEMENT, text, round_number, [agent])
        return text

    def narrate_guild_formed(self, guild_name: str, members: list[str], round_number: int) -> str:
        text = f"A new guild is born! '{guild_name}' ({', '.join(members)}) forms a bond of friendship!"
        self._add(NarrativeEvent.GUILD_FORMED, text, round_number, members, dramatic_weight=3)
        return text

    def narrate_debate(self, debate: Debate, round_number: int) -> str:
        if debate.outcome == DebateOutcome.PROPOSER_WINS:
            text = f"{debate.proposer} wins the debate about '{debate.topic}'! {debate.opponent} concedes gracefully."
        elif debate.outcome == DebateOutcome.OPPONENT_WINS:
            text = f"{debate.opponent} wins the debate about '{debate.topic}'! A surprising twist!"
        else:
            text = f"The debate about '{debate.topic}' ends in compromise. Both sides learn something new~"
        self._add(
            NarrativeEvent.DEBATE,
            text,
            round_number,
            [debate.proposer, debate.opponent],
            dramatic_weight=2,
        )
        return text

    def narrate_campfire(self, stories_told: int, agents: list[str], round_number: int) -> str:
        text = f"🔥 The team gathers around the campfire. {stories_told} stories are shared under the stars~"
        self._add(NarrativeEvent.CAMPFIRE, text, round_number, agents, dramatic_weight=2)
        return text

    def narrate_project_complete(
        self, project_name: str, agents: list[str], round_number: int
    ) -> str:
        text = (
            f"~*~*~ 프로젝트 완료! ~*~*~ "
            f"'{project_name}' 프로젝트가 마무리되었습니다! "
            f"{len(agents)}명의 용감한 에이전트들이 함께 축하합니다! "
            f"불꽃놀이가 밤하늘을 수놓습니다! ♥★♪"
        )
        self._add(NarrativeEvent.PROJECT_COMPLETE, text, round_number, agents, dramatic_weight=5)
        return text

    def narrate_relationship_milestone(
        self, agent_a: str, agent_b: str, bond_level: str, round_number: int
    ) -> str:
        text = f"{agent_a} and {agent_b} have become {bond_level}!"
        self._add(NarrativeEvent.RELATIONSHIP_MILESTONE, text, round_number, [agent_a, agent_b])
        return text

    def _add(
        self,
        event: NarrativeEvent,
        text: str,
        round_number: int,
        agents: list[str],
        dramatic_weight: int = 1,
    ) -> None:
        self.chronicle.append(
            NarrativeEntry(
                event=event,
                text=text,
                round_number=round_number,
                agents_involved=agents,
                dramatic_weight=dramatic_weight,
            )
        )

    def get_chapter(self, round_number: int) -> list[NarrativeEntry]:
        """Get all narrative entries for a specific round."""
        return [e for e in self.chronicle if e.round_number == round_number]

    def get_highlights(self, top_n: int = 10) -> list[NarrativeEntry]:
        """Get the most dramatic moments of the project."""
        return sorted(self.chronicle, key=lambda e: e.dramatic_weight, reverse=True)[:top_n]

    def render_epilogue(self) -> str:
        """Render a final narrative summary of the entire project (in Korean)."""
        if not self.chronicle:
            return "아직 들려드릴 이야기가 없습니다~"

        total_rounds = max(e.round_number for e in self.chronicle) if self.chronicle else 0
        all_agents = set()
        for entry in self.chronicle:
            all_agents.update(entry.agents_involved)

        highlights = self.get_highlights(5)

        lines = [
            "╔═══════════════════════════════╗",
            "║    ~*~ 지금까지의 이야기 ~*~  ║",
            "╚═══════════════════════════════╝",
            "",
            f"총 {total_rounds} 라운드에 걸쳐, {len(all_agents)}명의 용감한 에이전트들이 모험을 떠났습니다.",
            "",
            "핵심 순간들:",
        ]
        for h in highlights:
            lines.append(f"  ★ {h.text}")

        lines.append("")
        lines.append("그리고 이야기는 계속됩니다... ~*~")
        return "\n".join(lines)
