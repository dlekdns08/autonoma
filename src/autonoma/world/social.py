"""Group dynamics: guilds, gossip, campfires, debates and the reputation leaderboard."""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from enum import Enum

from autonoma.world.achievements import AgentStats
from autonoma.world.personality import (
    AgentBones,
)
from autonoma.world.relationships import RelationshipGraph

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 5. Guild / Team Formation System
# ═══════════════════════════════════════════════════════════════════════════════


class GuildRole(str, Enum):
    LEADER = "leader"
    MEMBER = "member"
    MENTOR = "mentor"
    APPRENTICE = "apprentice"


@dataclass
class Guild:
    """A sub-team formed by agents working closely together."""

    name: str
    motto: str
    members: dict[str, GuildRole] = field(default_factory=dict)
    founded_round: int = 0
    total_tasks_completed: int = 0
    synergy_bonus: float = 0.0  # XP multiplier (0.0 = no bonus, 0.5 = +50%)

    @property
    def size(self) -> int:
        return len(self.members)

    def add_member(self, agent_name: str, role: GuildRole = GuildRole.MEMBER) -> None:
        self.members[agent_name] = role

    def calculate_synergy(self, relationship_graph: RelationshipGraph) -> float:
        """Calculate synergy bonus based on average mutual trust."""
        names = list(self.members.keys())
        if len(names) < 2:
            return 0.0
        total_trust = 0.0
        pairs = 0
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                total_trust += relationship_graph.get(a, b).trust
                total_trust += relationship_graph.get(b, a).trust
                pairs += 2
        avg_trust = total_trust / max(1, pairs)
        self.synergy_bonus = max(0.0, (avg_trust - 0.5) * 2)  # 0% at 0.5 trust, 100% at 1.0
        return self.synergy_bonus

    def get_banner(self) -> str:
        leader = next((n for n, r in self.members.items() if r == GuildRole.LEADER), "???")
        return (
            f"~*~ {self.name} ~*~\n"
            f'  "{self.motto}"\n'
            f"  Leader: {leader} | Members: {self.size} | "
            f"Synergy: +{self.synergy_bonus * 100:.0f}%"
        )


class GuildRegistry:
    """Manages all guilds in the world."""

    def __init__(self) -> None:
        self.guilds: dict[str, Guild] = {}

    def create(self, name: str, motto: str, leader: str, round_number: int = 0) -> Guild:
        guild = Guild(name=name, motto=motto, founded_round=round_number)
        guild.add_member(leader, GuildRole.LEADER)
        self.guilds[name] = guild
        return guild

    def get_agent_guild(self, agent_name: str) -> Guild | None:
        for guild in self.guilds.values():
            if agent_name in guild.members:
                return guild
        return None

    def auto_form_guilds(
        self, agent_names: list[str], relationship_graph: RelationshipGraph, round_number: int
    ) -> list[Guild]:
        """Automatically form guilds based on strong relationships."""
        formed: list[Guild] = []
        assigned: set[str] = set()

        # Find clusters of high-trust agents
        for name in agent_names:
            if name in assigned or self.get_agent_guild(name):
                continue
            friends = relationship_graph.get_friends(name, threshold=0.6)
            available_friends = [
                f for f in friends if f not in assigned and not self.get_agent_guild(f)
            ]

            if available_friends:
                guild_name = f"Team {name[:4]}"
                motto_options = [
                    "Together we code!",
                    "Stronger together~",
                    "One for all!",
                    "Dream team!",
                    "Unstoppable force~",
                ]
                motto = random.choice(motto_options)
                guild = self.create(guild_name, motto, name, round_number)
                assigned.add(name)
                for friend in available_friends[:3]:  # Max 4 per guild
                    guild.add_member(friend)
                    assigned.add(friend)
                guild.calculate_synergy(relationship_graph)
                formed.append(guild)

        return formed


# ═══════════════════════════════════════════════════════════════════════════════
# 6. Gossip Network
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class GossipItem:
    """A piece of social intelligence shared between agents."""

    about: str  # Who the gossip is about
    content: str  # What was observed
    spreader: str  # Who shared it
    original_observer: str  # Who first saw it
    round_number: int = 0
    spread_count: int = 1
    sentiment: str = "neutral"  # positive/neutral/negative

    def __str__(self) -> str:
        emoji = (
            "♥" if self.sentiment == "positive" else "✖" if self.sentiment == "negative" else "~"
        )
        return f"{emoji} About {self.about}: {self.content} (from {self.original_observer})"


class GossipNetwork:
    """Manages social intelligence flow between agents.

    Agents observe each other's actions and share observations.
    Gossip affects relationships and reputation.
    """

    def __init__(self) -> None:
        self.items: list[GossipItem] = []
        self._heard_by: dict[int, set[str]] = {}  # gossip_index -> set of agents who heard it

    def observe(
        self,
        observer: str,
        about: str,
        content: str,
        sentiment: str = "neutral",
        round_number: int = 0,
    ) -> GossipItem:
        """Record an observation about another agent."""
        item = GossipItem(
            about=about,
            content=content,
            spreader=observer,
            original_observer=observer,
            round_number=round_number,
            sentiment=sentiment,
        )
        idx = len(self.items)
        self.items.append(item)
        self._heard_by[idx] = {observer}
        return item

    def spread(self, spreader: str, listener: str, max_items: int = 2) -> list[GossipItem]:
        """Agent shares gossip with another agent."""
        shared: list[GossipItem] = []
        for idx, item in enumerate(self.items):
            if len(shared) >= max_items:
                break
            if spreader in self._heard_by.get(idx, set()) and listener not in self._heard_by.get(
                idx, set()
            ):
                self._heard_by[idx].add(listener)
                item.spread_count += 1
                shared.append(item)
        return shared

    def get_gossip_about(self, agent_name: str) -> list[GossipItem]:
        return [g for g in self.items if g.about == agent_name]

    def get_reputation_summary(self, agent_name: str) -> str:
        """Get what others are saying about an agent."""
        gossip = self.get_gossip_about(agent_name)
        if not gossip:
            return "No gossip yet~"
        positive = sum(1 for g in gossip if g.sentiment == "positive")
        negative = sum(1 for g in gossip if g.sentiment == "negative")
        return f"♥{positive} ~{len(gossip) - positive - negative} ✖{negative} ({len(gossip)} total)"


# ═══════════════════════════════════════════════════════════════════════════════
# 7. Campfire - End-of-round knowledge sharing ritual
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class CampfireStory:
    """A story shared at the campfire - becomes part of collective memory."""

    teller: str
    title: str
    content: str
    moral: str  # The lesson learned
    round_number: int = 0
    listeners: list[str] = field(default_factory=list)
    reactions: dict[str, str] = field(default_factory=dict)  # agent -> reaction emoji

    def __str__(self) -> str:
        return f'🔥 {self.teller}: "{self.title}" - {self.moral}'


class Campfire:
    """The campfire is where agents share stories and lessons at the end of each round.

    Stories shared here become hindsight notes for all listeners.
    """

    def __init__(self) -> None:
        self.stories: list[CampfireStory] = []
        self.is_active: bool = False

    def gather(self) -> None:
        self.is_active = True

    def dismiss(self) -> None:
        self.is_active = False

    def tell_story(
        self,
        teller: str,
        title: str,
        content: str,
        moral: str,
        listeners: list[str],
        round_number: int = 0,
    ) -> CampfireStory:
        """An agent shares a story at the campfire."""
        story = CampfireStory(
            teller=teller,
            title=title,
            content=content,
            moral=moral,
            round_number=round_number,
            listeners=listeners,
        )
        self.stories.append(story)
        return story

    def react(self, story: CampfireStory, agent: str, reaction: str) -> None:
        """An agent reacts to a story."""
        story.reactions[agent] = reaction

    def get_recent_stories(self, count: int = 5) -> list[CampfireStory]:
        return self.stories[-count:]


# ═══════════════════════════════════════════════════════════════════════════════
# 8. Conflict Resolution / Debate System
# ═══════════════════════════════════════════════════════════════════════════════


class DebateOutcome(str, Enum):
    PROPOSER_WINS = "proposer_wins"
    OPPONENT_WINS = "opponent_wins"
    COMPROMISE = "compromise"
    UNRESOLVED = "unresolved"


@dataclass
class Debate:
    """A structured disagreement between two agents."""

    topic: str
    proposer: str
    opponent: str
    proposer_argument: str = ""
    opponent_argument: str = ""
    outcome: DebateOutcome = DebateOutcome.UNRESOLVED
    round_number: int = 0
    audience: list[str] = field(default_factory=list)
    votes: dict[str, str] = field(default_factory=dict)  # agent -> "proposer" or "opponent"

    def resolve(self) -> DebateOutcome:
        """Resolve the debate by audience votes."""
        if not self.votes:
            self.outcome = DebateOutcome.COMPROMISE
            return self.outcome

        proposer_votes = sum(1 for v in self.votes.values() if v == "proposer")
        opponent_votes = sum(1 for v in self.votes.values() if v == "opponent")

        if proposer_votes > opponent_votes:
            self.outcome = DebateOutcome.PROPOSER_WINS
        elif opponent_votes > proposer_votes:
            self.outcome = DebateOutcome.OPPONENT_WINS
        else:
            self.outcome = DebateOutcome.COMPROMISE

        return self.outcome


class DebateArena:
    """Manages debates between agents for conflict resolution."""

    def __init__(self) -> None:
        self.debates: list[Debate] = []

    def start_debate(
        self,
        topic: str,
        proposer: str,
        opponent: str,
        audience: list[str],
        round_number: int = 0,
    ) -> Debate:
        debate = Debate(
            topic=topic,
            proposer=proposer,
            opponent=opponent,
            audience=audience,
            round_number=round_number,
        )
        self.debates.append(debate)
        return debate

    def get_agent_record(self, agent: str) -> dict[str, int]:
        """Get win/loss/draw record for an agent."""
        wins = 0
        losses = 0
        draws = 0
        for d in self.debates:
            if d.outcome == DebateOutcome.UNRESOLVED:
                continue
            if d.proposer == agent:
                if d.outcome == DebateOutcome.PROPOSER_WINS:
                    wins += 1
                elif d.outcome == DebateOutcome.OPPONENT_WINS:
                    losses += 1
                else:
                    draws += 1
            elif d.opponent == agent:
                if d.outcome == DebateOutcome.OPPONENT_WINS:
                    wins += 1
                elif d.outcome == DebateOutcome.PROPOSER_WINS:
                    losses += 1
                else:
                    draws += 1
        return {"wins": wins, "losses": losses, "draws": draws}


# ═══════════════════════════════════════════════════════════════════════════════
# 9. Reputation Leaderboard
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class ReputationScore:
    """Composite reputation score for the leaderboard."""

    agent_name: str
    species: str = ""
    level: int = 1
    total_xp: int = 0
    tasks_completed: int = 0
    trust_avg: float = 0.5
    gossip_score: int = 0  # positive - negative
    debate_wins: int = 0
    achievement_count: int = 0

    @property
    def composite_score(self) -> float:
        """Weighted composite reputation score."""
        return (
            self.total_xp * 1.0
            + self.tasks_completed * 20.0
            + self.trust_avg * 100.0
            + self.gossip_score * 10.0
            + self.debate_wins * 15.0
            + self.achievement_count * 25.0
        )


class Leaderboard:
    """Maintains and renders the reputation leaderboard."""

    def __init__(self) -> None:
        self.scores: dict[str, ReputationScore] = {}

    def update(
        self,
        agent_name: str,
        stats: AgentStats,
        bones: AgentBones,
        relationship_graph: RelationshipGraph,
        gossip_network: GossipNetwork,
        debate_arena: DebateArena,
    ) -> ReputationScore:
        """Recalculate an agent's reputation score."""
        # Average trust others have in this agent
        trust_values = [
            rel.trust
            for (frm, to), rel in relationship_graph._graph.items()
            if to == agent_name and rel.familiarity > 0
        ]
        trust_avg = sum(trust_values) / max(1, len(trust_values))

        # Gossip score
        gossip = gossip_network.get_gossip_about(agent_name)
        positive = sum(1 for g in gossip if g.sentiment == "positive")
        negative = sum(1 for g in gossip if g.sentiment == "negative")

        # Debate record
        record = debate_arena.get_agent_record(agent_name)

        evolved_species, _ = bones.get_evolved_form(stats.level)

        score = ReputationScore(
            agent_name=agent_name,
            species=evolved_species,
            level=stats.level,
            total_xp=stats.total_xp_earned,
            tasks_completed=stats.tasks_completed,
            trust_avg=trust_avg,
            gossip_score=positive - negative,
            debate_wins=record["wins"],
            achievement_count=len(stats.achievements),
        )
        self.scores[agent_name] = score
        return score

    def get_ranking(self) -> list[ReputationScore]:
        """Get all agents ranked by composite score."""
        return sorted(self.scores.values(), key=lambda s: s.composite_score, reverse=True)

    def get_top(self, n: int = 5) -> list[ReputationScore]:
        return self.get_ranking()[:n]

    def render(self) -> str:
        """Render kawaii leaderboard text."""
        ranking = self.get_ranking()
        if not ranking:
            return "(^_^) No rankings yet~"

        medals = ["👑", "🥈", "🥉"]
        lines = ["~*~ REPUTATION LEADERBOARD ~*~", ""]
        for i, score in enumerate(ranking):
            medal = medals[i] if i < 3 else f"#{i + 1}"
            lines.append(
                f"  {medal} {score.agent_name} "
                f"({score.species} Lv{score.level}) "
                f"- Score: {score.composite_score:.0f}"
            )
        return "\n".join(lines)
