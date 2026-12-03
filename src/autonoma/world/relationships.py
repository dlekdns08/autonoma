"""Directional trust and relationship graph between agents."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from autonoma.world._events import _fire_event

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 2. Relationship & Trust Graph
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class Relationship:
    trust: float = 0.5
    familiarity: int = 0
    last_interaction: str = ""
    sentiment: str = "neutral"
    shared_tasks: int = 0
    conflicts: int = 0

    def record_interaction(self, description: str, positive: bool = True) -> None:
        self.familiarity += 1
        self.last_interaction = description
        delta = 0.1 if positive else -0.15
        self.trust = max(0.0, min(1.0, self.trust + delta))
        if self.trust > 0.7:
            self.sentiment = "positive"
        elif self.trust < 0.3:
            self.sentiment = "negative"
        else:
            self.sentiment = "neutral"

    def record_conflict(self, description: str) -> None:
        """Record a conflict/disagreement between agents."""
        self.conflicts += 1
        self.record_interaction(f"Conflict: {description}", positive=False)

    def record_collaboration(self, description: str) -> None:
        """Record successful collaboration."""
        self.shared_tasks += 1
        self.record_interaction(f"Collab: {description}", positive=True)

    @property
    def bond_level(self) -> str:
        """Kawaii bond level description."""
        if self.trust >= 0.9:
            return "soulmates ♥♥♥"
        elif self.trust >= 0.7:
            return "best friends ♥♥"
        elif self.trust >= 0.5:
            return "friends ♥"
        elif self.trust >= 0.3:
            return "acquaintances ~"
        else:
            return "rivals ✖"


class RelationshipGraph:
    def __init__(self) -> None:
        self._graph: dict[tuple[str, str], Relationship] = {}

    def get(self, from_agent: str, to_agent: str) -> Relationship:
        key = (from_agent, to_agent)
        if key not in self._graph:
            self._graph[key] = Relationship()
        return self._graph[key]

    def record(
        self, from_agent: str, to_agent: str, description: str, positive: bool = True
    ) -> None:
        rel = self.get(from_agent, to_agent)
        rel.record_interaction(description, positive)
        _fire_event(
            "relationship.update",
            from_agent=from_agent,
            to_agent=to_agent,
            description=description,
            positive=positive,
            trust=rel.trust,
        )

    def decay_all(self, decay_rate: float = 0.02) -> None:
        """Reduce all trust values toward 0 by ``decay_rate * current_trust``.

        Called once per round so long-dormant relationships slowly fade.
        Trust of 0.8 → 0.784 (never goes negative, never goes below 0).
        """
        for rel in self._graph.values():
            if rel.trust > 0.0:
                rel.trust = max(0.0, rel.trust - decay_rate * rel.trust)
            elif rel.trust < 0.0:
                rel.trust = min(0.0, rel.trust - decay_rate * rel.trust)

    def get_strong_pairs(self, threshold: float = 0.7) -> list[tuple[str, str]]:
        """Return all (from, to) pairs whose trust is above ``threshold``.

        These are "squad bonus" pairs — agents that trust each other enough
        to earn collaborative perks.
        """
        return [(frm, to) for (frm, to), rel in self._graph.items() if rel.trust >= threshold]

    def get_friends(self, agent: str, threshold: float = 0.7) -> list[str]:
        return [
            to for (frm, to), rel in self._graph.items() if frm == agent and rel.trust >= threshold
        ]

    def get_rivals(self, agent: str, threshold: float = 0.3) -> list[str]:
        return [
            to
            for (frm, to), rel in self._graph.items()
            if frm == agent and rel.trust < threshold and rel.familiarity > 0
        ]

    def get_summary_for(self, agent: str) -> str:
        lines = []
        for (frm, to), rel in self._graph.items():
            if frm == agent and rel.familiarity > 0:
                emoji = (
                    "♥"
                    if rel.sentiment == "positive"
                    else "~"
                    if rel.sentiment == "neutral"
                    else "✖"
                )
                lines.append(
                    f"  {emoji} {to}: {rel.bond_level} (trust={rel.trust:.1f}, x{rel.familiarity})"
                )
        return "\n".join(lines) if lines else "  No relationships yet"

    def get_all_pairs(self) -> list[tuple[str, str, Relationship]]:
        return [(frm, to, rel) for (frm, to), rel in self._graph.items() if rel.familiarity > 0]
