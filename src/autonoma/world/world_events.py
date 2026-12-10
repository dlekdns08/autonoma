"""Dynamic world events: templates, the pending queue and the ledger."""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from autonoma.world._events import _fire_event

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 11. World Events (expanded with chain reactions)
# ═══════════════════════════════════════════════════════════════════════════════


class WorldEventType(str, Enum):
    REQUIREMENT_CHANGE = "requirement_change"
    BUG_DISCOVERED = "bug_discovered"
    PRIORITY_ESCALATION = "priority_escalation"
    MORALE_BOOST = "morale_boost"
    COFFEE_BREAK = "coffee_break"
    INSPIRATION = "inspiration"
    CHALLENGE = "challenge"
    THUNDERSTORM = "thunderstorm"
    LUCKY_STAR = "lucky_star"
    RIVAL_APPEARS = "rival_appears"
    MENTORSHIP = "mentorship"
    TREASURE_FOUND = "treasure_found"
    FRIENDSHIP_DAY = "friendship_day"


@dataclass
class WorldEvent:
    event_type: WorldEventType
    title: str
    description: str
    round_number: int
    affects: list[str] = field(default_factory=list)
    resolved: bool = False
    chain_event: WorldEventType | None = None  # Triggers another event

    def __str__(self) -> str:
        return f"[{self.event_type.value}] {self.title}"


EVENT_TEMPLATES = [
    {
        "type": WorldEventType.MORALE_BOOST,
        "title": "Team Spirit! ♥",
        "description": "The team is feeling great! All agents get a mood boost.",
        "min_round": 3,
    },
    {
        "type": WorldEventType.COFFEE_BREAK,
        "title": "Coffee Break! ☕",
        "description": "Everyone takes a moment to recharge. +5 XP to all.",
        "min_round": 4,
    },
    {
        "type": WorldEventType.INSPIRATION,
        "title": "Flash of Inspiration! ★",
        "description": "A creative breakthrough! Random agent gets +25 XP.",
        "min_round": 2,
    },
    {
        "type": WorldEventType.CHALLENGE,
        "title": "Pop Quiz! ♪",
        "description": "A reviewer challenges the team's work quality.",
        "min_round": 4,
    },
    {
        "type": WorldEventType.THUNDERSTORM,
        "title": "Thunderstorm! ⚡",
        "description": "Dark clouds gather! Agents with low patience get frustrated.",
        "min_round": 5,
        "chain": WorldEventType.MORALE_BOOST,  # Storm passes, morale rises
    },
    {
        "type": WorldEventType.LUCKY_STAR,
        "title": "Lucky Star! ☆",
        "description": "A shooting star! Everyone makes a wish. +10 XP to all!",
        "min_round": 6,
    },
    {
        "type": WorldEventType.RIVAL_APPEARS,
        "title": "Rival Arrives! ✖",
        "description": "A mysterious rival agent appears! Time to prove your worth.",
        "min_round": 3,
        "chain": WorldEventType.CHALLENGE,
    },
    {
        "type": WorldEventType.MENTORSHIP,
        "title": "Mentorship Moment! ♥",
        "description": "The highest-level agent offers wisdom to the newest member.",
        "min_round": 4,
    },
    {
        "type": WorldEventType.TREASURE_FOUND,
        "title": "Treasure Found! ★",
        "description": "A hidden treasure is discovered! +50 XP to the finder!",
        "min_round": 7,
    },
    {
        "type": WorldEventType.FRIENDSHIP_DAY,
        "title": "Friendship Day! ♥♥♥",
        "description": "It's Friendship Day! All trust scores get a small boost.",
        "min_round": 5,
    },
]


class WorldEventQueue:
    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self.events: list[WorldEvent] = []
        self._history: list[WorldEvent] = []
        self._event_probability = 0.25
        self._chain_queue: list[WorldEventType] = []

    def maybe_generate(self, round_number: int, agent_names: list[str]) -> WorldEvent | None:
        # Process chain events first
        if self._chain_queue:
            chain_type = self._chain_queue.pop(0)
            template = next((t for t in EVENT_TEMPLATES if t["type"] == chain_type), None)
            if template:
                event = WorldEvent(
                    event_type=chain_type,
                    title=f"[Chain] {template['title']}",
                    description=template["description"],
                    round_number=round_number,
                )
                self.events.append(event)
                self._history.append(event)
                return event

        if self._rng.random() > self._event_probability:
            return None

        eligible = [t for t in EVENT_TEMPLATES if t["min_round"] <= round_number]
        if not eligible:
            return None

        template = self._rng.choice(eligible)
        affected = []
        if agent_names and self._rng.random() < 0.5:
            affected = [self._rng.choice(agent_names)]

        event = WorldEvent(
            event_type=template["type"],
            title=template["title"],
            description=template["description"],
            round_number=round_number,
            affects=affected,
            chain_event=template.get("chain"),
        )
        self.events.append(event)
        self._history.append(event)

        # Queue chain event for next round
        if event.chain_event:
            self._chain_queue.append(event.chain_event)

        return event

    def get_unresolved(self) -> list[WorldEvent]:
        return [e for e in self.events if not e.resolved]

    def resolve(self, event: WorldEvent) -> None:
        event.resolved = True


@dataclass
class WorldEventLedgerEntry:
    """Immutable record of a processed world event."""

    event_type: str
    title: str
    description: str
    round_number: int
    triggered_by: str  # agent name or "system"
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


class WorldEventLedger(WorldEventQueue):
    """WorldEventQueue extended with an append-only event ledger.

    Every event that is generated is also written to an in-memory ledger
    so callers can query history by round, type, or recency.
    """

    def __init__(self, seed: int = 42) -> None:
        super().__init__(seed=seed)
        self._ledger: list[WorldEventLedgerEntry] = []

    def _record_ledger(
        self, event: WorldEvent, triggered_by: str = "system"
    ) -> WorldEventLedgerEntry:
        entry = WorldEventLedgerEntry(
            event_type=event.event_type.value,
            title=event.title,
            description=event.description,
            round_number=event.round_number,
            triggered_by=triggered_by,
        )
        self._ledger.append(entry)
        _fire_event(
            "world.event_ledger_entry",
            event_type=entry.event_type,
            title=entry.title,
            description=entry.description,
            round=entry.round_number,
            triggered_by=entry.triggered_by,
            timestamp=entry.timestamp,
        )
        return entry

    def maybe_generate(
        self,
        round_number: int,
        agent_names: list[str],
        triggered_by: str = "system",
    ) -> WorldEvent | None:  # type: ignore[override]
        event = super().maybe_generate(round_number, agent_names)
        if event is not None:
            self._record_ledger(event, triggered_by=triggered_by)
        return event

    def get_ledger(self, limit: int = 50) -> list[WorldEventLedgerEntry]:
        """Return the most recent ``limit`` ledger entries (newest last)."""
        return self._ledger[-limit:]
