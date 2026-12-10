"""Letters between agents and fortune cookies."""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass

from autonoma.world._events import _fire_event

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 18. Love Letters & Hate Mail
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class Letter:
    """A letter sent between agents based on their relationship."""

    sender: str
    recipient: str
    letter_type: str  # "love", "rivalry", "thank_you", "challenge"
    content: str
    round_number: int

    def __str__(self) -> str:
        icons = {"love": "💌", "rivalry": "⚔", "thank_you": "🎁", "challenge": "🗡"}
        return (
            f"{icons.get(self.letter_type, '✉')} {self.sender} → {self.recipient}: {self.content}"
        )


LOVE_TEMPLATES = [
    "Dear {recipient}, working with you makes every bug worth fixing! ♥ From, {sender}",
    "{recipient}~! You're the best teammate a {species} could ask for! ♥♥ Love, {sender}",
    "To {recipient}: Our friendship is my favorite achievement. Never change! ♥ — {sender}",
    "Hey {recipient}, you + me = unstoppable! Let's keep being awesome~ ♥ {sender}",
]


RIVALRY_TEMPLATES = [
    "Dear {recipient}, I WILL surpass you. Watch your back! ✖ — {sender}",
    "{recipient}... the leaderboard gap between us is about to CLOSE. ✖ — {sender}",
    "To my rival {recipient}: May the best {species} win! ⚔ — {sender}",
    "Hey {recipient}, your code is... fine. Mine's better though. ✖ {sender}",
]


THANK_YOU_TEMPLATES = [
    "Dear {recipient}, thanks for the help today! You're a real one. ★ — {sender}",
    "{recipient}! That mentorship moment meant everything. Thank you~ ★ — {sender}",
]


CHALLENGE_TEMPLATES = [
    "CHALLENGE: {recipient}, I bet I can complete more tasks than you this round! ⚔ — {sender}",
    "{recipient}, race you to the next level up! Loser tells a campfire story. ⚔ — {sender}",
]


class PostOffice:
    """Manages letters between agents based on relationship changes."""

    def __init__(self) -> None:
        self.mailbox: dict[str, list[Letter]] = {}  # recipient -> letters
        self.all_letters: list[Letter] = []

    def check_and_send(
        self,
        sender: str,
        recipient: str,
        trust: float,
        sender_species: str,
        round_number: int,
    ) -> Letter | None:
        """Auto-generate a letter based on relationship trust level."""
        # Already sent a letter this round?
        recent = [
            letter
            for letter in self.all_letters
            if letter.sender == sender
            and letter.recipient == recipient
            and letter.round_number == round_number
        ]
        if recent:
            return None

        letter_type = None
        templates = None

        if trust >= 0.9:
            letter_type = "love"
            templates = LOVE_TEMPLATES
        elif trust <= 0.15:
            letter_type = "rivalry"
            templates = RIVALRY_TEMPLATES
        elif trust >= 0.7:
            letter_type = "thank_you"
            templates = THANK_YOU_TEMPLATES
        else:
            return None

        content = random.choice(templates).format(
            sender=sender,
            recipient=recipient,
            species=sender_species,
        )
        letter = Letter(
            sender=sender,
            recipient=recipient,
            letter_type=letter_type,
            content=content,
            round_number=round_number,
        )
        self.mailbox.setdefault(recipient, []).append(letter)
        self.all_letters.append(letter)
        _fire_event(
            "letter.sent",
            sender=sender,
            recipient=recipient,
            letter_type=letter_type,
            round=round_number,
        )
        return letter

    def send_challenge(
        self, sender: str, recipient: str, sender_species: str, round_number: int
    ) -> Letter:
        content = random.choice(CHALLENGE_TEMPLATES).format(
            sender=sender,
            recipient=recipient,
            species=sender_species,
        )
        letter = Letter(
            sender=sender,
            recipient=recipient,
            letter_type="challenge",
            content=content,
            round_number=round_number,
        )
        self.mailbox.setdefault(recipient, []).append(letter)
        self.all_letters.append(letter)
        _fire_event(
            "letter.sent",
            sender=sender,
            recipient=recipient,
            letter_type="challenge",
            round=round_number,
        )
        return letter

    def get_mail(self, agent_name: str) -> list[Letter]:
        return self.mailbox.get(agent_name, [])

    def get_unread(self, agent_name: str) -> list[Letter]:
        """Get all letters for an agent (and clear the mailbox)."""
        letters = self.mailbox.pop(agent_name, [])
        return letters


# ═══════════════════════════════════════════════════════════════════════════════
# 19. Fortune Cookies
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class FortuneCookie:
    """A fortune cookie with a prediction and bonus effect."""

    recipient: str
    fortune: str
    condition: str  # What fulfills the fortune
    bonus_xp: int
    round_given: int
    fulfilled: bool = False
    picked_up: bool = False

    def __str__(self) -> str:
        status = "✓" if self.fulfilled else "◇"
        return f"🥠{status} {self.fortune} (+{self.bonus_xp}XP if fulfilled)"


FORTUNE_TEMPLATES = [
    {
        "fortune": "Create a file today and good luck will follow~",
        "condition": "create_file",
        "xp": 20,
    },
    {
        "fortune": "Send a message to a friend for double karma!",
        "condition": "send_message",
        "xp": 15,
    },
    {
        "fortune": "Complete a task before nightfall for bonus XP!",
        "condition": "complete_task",
        "xp": 25,
    },
    {
        "fortune": "Help someone today and the universe will reward you~",
        "condition": "request_help",
        "xp": 20,
    },
    {
        "fortune": "A surprise awaits if you survive the next storm...",
        "condition": "survive_storm",
        "xp": 30,
    },
    {
        "fortune": "Your lucky number is 7. Do 7 things today!",
        "condition": "seven_actions",
        "xp": 35,
    },
    {
        "fortune": "Share gossip with someone new for a twist of fate!",
        "condition": "share_gossip",
        "xp": 15,
    },
    {
        "fortune": "Tell a story at the campfire to unlock your potential~",
        "condition": "tell_story",
        "xp": 20,
    },
    {
        "fortune": "Your bond with a teammate will grow stronger today!",
        "condition": "strengthen_bond",
        "xp": 15,
    },
    {
        "fortune": "A dream tonight will reveal hidden truths...",
        "condition": "have_dream",
        "xp": 10,
    },
]


class FortuneCookieJar:
    """Distributes fortune cookies to agents."""

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self.active_fortunes: dict[str, FortuneCookie] = {}  # agent -> active fortune
        self.history: list[FortuneCookie] = []

    def give_cookie(self, agent_name: str, round_number: int) -> FortuneCookie | None:
        """Give a fortune cookie to an agent (one at a time)."""
        if agent_name in self.active_fortunes:
            return None

        template = self._rng.choice(FORTUNE_TEMPLATES)
        cookie = FortuneCookie(
            recipient=agent_name,
            fortune=template["fortune"],
            condition=template["condition"],
            bonus_xp=template["xp"],
            round_given=round_number,
        )
        self.active_fortunes[agent_name] = cookie
        self.history.append(cookie)
        return cookie

    def check_fulfillment(self, agent_name: str, action: str) -> FortuneCookie | None:
        """Check if an action fulfills the agent's fortune."""
        cookie = self.active_fortunes.get(agent_name)
        if not cookie or cookie.fulfilled:
            return None

        if cookie.condition == action:
            cookie.fulfilled = True
            del self.active_fortunes[agent_name]
            return cookie
        return None

    def get_active_fortune(self, agent_name: str) -> FortuneCookie | None:
        return self.active_fortunes.get(agent_name)

    def open_cookie(self, agent_name: str) -> FortuneCookie | None:
        """Mark the agent's active cookie as physically picked up.

        Idempotent: returns None if the agent has no active cookie or the
        cookie has already been opened. The cookie stays in ``active_fortunes``
        so the action-based fulfilment in ``check_fulfillment`` can still fire.
        """
        cookie = self.active_fortunes.get(agent_name)
        if cookie is None or cookie.picked_up:
            return None
        cookie.picked_up = True
        return cookie
