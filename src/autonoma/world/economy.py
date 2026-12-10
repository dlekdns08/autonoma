"""Item trading between agents."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from autonoma.world._events import _fire_event

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 16. Trading Post (Skill Point Exchange)
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class Trade:
    """A skill point trade between two agents."""

    trader: str
    receiver: str
    offered_stat: str
    offered_amount: int
    requested_stat: str
    requested_amount: int
    round_number: int
    accepted: bool = False

    def __str__(self) -> str:
        status = "✓" if self.accepted else "?"
        return (
            f"{status} {self.trader} offers {self.offered_stat}+{self.offered_amount} "
            f"for {self.requested_stat}+{self.requested_amount} from {self.receiver}"
        )


class TradingPost:
    """Manages skill point trading between agents."""

    def __init__(self) -> None:
        self.trades: list[Trade] = []
        self.balances: dict[str, dict[str, int]] = {}  # agent -> stat bonuses

    def propose_trade(
        self,
        trader: str,
        receiver: str,
        offered_stat: str,
        offered_amount: int,
        requested_stat: str,
        requested_amount: int,
        round_number: int,
    ) -> Trade:
        trade = Trade(
            trader=trader,
            receiver=receiver,
            offered_stat=offered_stat,
            offered_amount=offered_amount,
            requested_stat=requested_stat,
            requested_amount=requested_amount,
            round_number=round_number,
        )
        self.trades.append(trade)
        return trade

    def accept_trade(self, trade: Trade) -> bool:
        """Execute a trade - swap stat bonuses."""
        if trade.accepted:
            return False
        trade.accepted = True

        # Apply bonuses
        self.balances.setdefault(trade.receiver, {})
        self.balances.setdefault(trade.trader, {})

        self.balances[trade.receiver][trade.offered_stat] = (
            self.balances[trade.receiver].get(trade.offered_stat, 0) + trade.offered_amount
        )
        self.balances[trade.trader][trade.requested_stat] = (
            self.balances[trade.trader].get(trade.requested_stat, 0) + trade.requested_amount
        )

        # Deduct from traders
        self.balances[trade.trader][trade.offered_stat] = (
            self.balances[trade.trader].get(trade.offered_stat, 0) - trade.offered_amount
        )
        self.balances[trade.receiver][trade.requested_stat] = (
            self.balances[trade.receiver].get(trade.requested_stat, 0) - trade.requested_amount
        )

        _fire_event(
            "trade.completed",
            trader=trade.trader,
            receiver=trade.receiver,
            offered_stat=trade.offered_stat,
            offered_amount=trade.offered_amount,
            requested_stat=trade.requested_stat,
            requested_amount=trade.requested_amount,
        )
        return True

    def get_bonus(self, agent_name: str, stat: str) -> int:
        """Get the trade bonus for a given stat."""
        return self.balances.get(agent_name, {}).get(stat, 0)

    def auto_trade(
        self,
        agent_a: str,
        agent_b: str,
        stats_a: dict[str, int],
        stats_b: dict[str, int],
        trust: float,
        round_number: int,
    ) -> Trade | None:
        """Automatically propose a trade if trust is high enough."""
        if trust < 0.6:
            return None

        # Find complementary stats: A's highest vs B's highest
        a_best = max(stats_a, key=stats_a.get)  # type: ignore[arg-type]
        b_best = max(stats_b, key=stats_b.get)  # type: ignore[arg-type]

        if a_best == b_best:
            return None

        trade = self.propose_trade(
            agent_a,
            agent_b,
            a_best,
            1,
            b_best,
            1,
            round_number,
        )
        self.accept_trade(trade)
        return trade
