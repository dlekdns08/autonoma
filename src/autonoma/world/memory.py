"""Two-layer agent memory: private experiences and team hindsight notes."""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime

from autonoma.errors import swallowed

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# 3. Two-Layer Memory (proper structural separation)
# ═══════════════════════════════════════════════════════════════════════════════


@dataclass
class MemoryEntry:
    text: str
    memory_type: str  # "lesson", "success", "failure", "observation"
    round_number: int = 0
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def __str__(self) -> str:
        icon = {"lesson": "📝", "success": "★", "failure": "✖", "observation": "👁"}.get(
            self.memory_type, "•"
        )
        return f"{icon} [R{self.round_number}] {self.text}"


@dataclass
class HindsightNote:
    """A structured lesson learned from experience - searchable by keywords.

    Ported from the Confucius Code Agent pattern: keyword-indexed notes that
    future sessions can auto-retrieve. Separate from episodic memories.
    """

    title: str
    lesson: str
    keywords: list[str]
    source_agent: str = ""
    round_number: int = 0
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    upvotes: int = 0  # Other agents can upvote useful notes

    def __str__(self) -> str:
        return f"📖 [{', '.join(self.keywords)}] {self.title}: {self.lesson}"

    def matches(self, query: str) -> bool:
        """Check if this note matches a keyword query."""
        q = query.lower()
        return (
            q in self.title.lower()
            or q in self.lesson.lower()
            or any(q in kw.lower() for kw in self.keywords)
        )


class AgentMemory:
    """Two-layer memory system: private experiences + shared hindsight notes.

    Layer 1 - Private Memories: personal experiences, observations, successes, failures
    Layer 2 - Hindsight Notes: structured lessons with keywords, shareable at campfire
    """

    MAX_PRIVATE_MEMORIES = 20
    MAX_HINDSIGHT_NOTES = 15

    # Bounded summary cache: more than this many distinct
    # (version, formatter, limit) keys are unlikely in practice.
    _SUMMARY_CACHE_MAX = 8

    def __init__(self) -> None:
        # Layer 1: Private episodic memory
        self.private: list[MemoryEntry] = []
        # Layer 2: Structured hindsight notes
        self.hindsight: list[HindsightNote] = []
        # Guards `self.private` against concurrent mutation+iteration.
        # `remember` is a sync method called from within async coroutines
        # (agents/base.py, agents/swarm.py); readers like `get_summary`,
        # `recall`, `to_dict` and the `entries` property also touch the
        # same list from sync contexts. Using a threading.Lock is the
        # conservative choice that covers both sync and any future cross-
        # thread callers without forcing the API to become async.
        self._private_lock = threading.Lock()
        # Summary cache — keyed by (memory_version, formatter-id, limit).
        # Strategies today are cheap Python, but the prompt path is LLM-
        # hot and future strategies may be LLM-backed; caching keeps the
        # per-round cost O(1) even if the formatter grows expensive.
        self._summary_cache: OrderedDict[tuple, str] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._memory_version: int = 0

    def remember(self, text: str, memory_type: str = "observation", round_number: int = 0) -> None:
        """Add a private memory."""
        entry = MemoryEntry(text=text, memory_type=memory_type, round_number=round_number)
        with self._private_lock:
            self.private.append(entry)
            if len(self.private) > self.MAX_PRIVATE_MEMORIES:
                self.private.sort(
                    key=lambda e: (e.memory_type in ("lesson", "failure"), e.round_number)
                )
                self.private = self.private[-self.MAX_PRIVATE_MEMORIES :]
            self._memory_version += 1
        with self._cache_lock:
            self._summary_cache.clear()

    def add_hindsight(
        self,
        title: str,
        lesson: str,
        keywords: list[str],
        source_agent: str = "",
        round_number: int = 0,
    ) -> HindsightNote:
        """Add a structured hindsight note (Layer 2)."""
        note = HindsightNote(
            title=title,
            lesson=lesson,
            keywords=keywords,
            source_agent=source_agent,
            round_number=round_number,
        )
        self.hindsight.append(note)
        if len(self.hindsight) > self.MAX_HINDSIGHT_NOTES:
            # Keep most-upvoted notes
            self.hindsight.sort(key=lambda n: (n.upvotes, n.round_number))
            self.hindsight = self.hindsight[-self.MAX_HINDSIGHT_NOTES :]
        with self._private_lock:
            self._memory_version += 1
        with self._cache_lock:
            self._summary_cache.clear()
        return note

    def search_hindsight(self, query: str) -> list[HindsightNote]:
        """Search hindsight notes by keyword (the retrieval pattern from Confucius)."""
        return [n for n in self.hindsight if n.matches(query)]

    def recall(self, keyword: str = "") -> list[MemoryEntry]:
        """Recall private memories, optionally filtered by keyword."""
        with self._private_lock:
            if not keyword:
                return self.private[-10:]
            return [e for e in self.private if keyword.lower() in e.text.lower()][-5:]

    def recall_semantic(self, query: str, k: int = 5) -> list[MemoryEntry]:
        """Embedding-based recall — feature #5.

        Falls back to ``recall(query)`` when ``sentence-transformers``
        isn't installed OR the on-the-fly encoding fails. The fallback
        is silent so callers can use this method unconditionally —
        deployments without RAG see the historical keyword behaviour.

        Embeddings are recomputed each call. AgentMemory is bounded
        (``MAX_PRIVATE_MEMORIES = 20``) so re-encoding ~20 short
        strings is cheap on the multilingual MiniLM model
        (~5–20 ms after warm-up). Caching them keyed by
        ``_memory_version`` is a future optimisation.
        """
        if not query:
            return self.recall("")
        # Take a snapshot under the lock so we don't observe partial
        # writes from a concurrent ``remember`` call.
        with self._private_lock:
            entries = list(self.private)
        if not entries:
            return []

        # Lazy import — keeps the world module's top-level imports free
        # of the heavy embedding stack.
        try:
            from autonoma.memory.embeddings import encode_texts, score_against
        except Exception as exc:
            swallowed(logger, "embedding import (keyword recall instead)", exc)
            return self.recall(query)

        texts = [e.text for e in entries]
        vecs = encode_texts(texts + [query])
        if vecs is None or len(vecs) != len(texts) + 1:
            # Backend missing or encode failed → fall back gracefully.
            return self.recall(query)
        candidate_vecs = vecs[:-1]
        query_vec = vecs[-1]
        scores = score_against(query_vec, candidate_vecs)

        # Pair entries with scores, sort by similarity desc, return top-k.
        # We tolerate a low-ish similarity floor (0.15) because diary
        # entries are short and the model occasionally lands a relevant
        # match below 0.3 cosine. A stricter floor here trades recall
        # for precision; tune via testing.
        ranked = sorted(zip(entries, scores), key=lambda p: p[1], reverse=True)
        top: list[MemoryEntry] = []
        for entry, sim in ranked:
            if len(top) >= k:
                break
            if sim < 0.15:
                continue
            top.append(entry)
        # If the floor wiped everything (e.g. an off-topic query), fall
        # back to plain recall so the agent isn't memory-blind.
        if not top:
            return self.recall(query)
        return top

    def get_summary(self, private_formatter=None, private_limit: int = 6) -> str:
        """Format both layers for injection into situation report.

        ``private_formatter`` is an optional ``(entries, limit) -> list[str]``
        callable from ``autonoma.harness.memory_strategies``. Passing ``None``
        preserves the pre-harness default (last 6 verbatim) so direct
        callers (tests, status dumps) don't need to know about policy.

        Cached by ``(memory_version, formatter-id, limit)``. Any
        ``remember``/``add_hindsight`` write invalidates the cache, so
        stale reads are not possible.
        """
        with self._private_lock:
            private_snapshot = list(self.private)
            version = self._memory_version

        cache_key = (version, id(private_formatter), private_limit)
        with self._cache_lock:
            cached = self._summary_cache.get(cache_key)
            if cached is not None:
                self._summary_cache.move_to_end(cache_key)
                return cached

        lines = []
        if private_snapshot:
            lines.append("  [Private Memories]")
            if private_formatter is None:
                lines.extend(f"    {e}" for e in private_snapshot[-private_limit:])
            else:
                lines.extend(private_formatter(private_snapshot, private_limit))
        else:
            lines.append("  No memories yet - this is a fresh start!")

        if self.hindsight:
            lines.append("  [Hindsight Notes]")
            for n in self.hindsight[-4:]:
                lines.append(f"    {n}")

        result = "\n".join(lines)
        with self._cache_lock:
            self._summary_cache[cache_key] = result
            while len(self._summary_cache) > self._SUMMARY_CACHE_MAX:
                self._summary_cache.popitem(last=False)
        return result

    def to_dict(self) -> dict:
        with self._private_lock:
            private_dump = [
                {"text": e.text, "type": e.memory_type, "round": e.round_number}
                for e in self.private
            ]
        return {
            "private": private_dump,
            "hindsight": [
                {
                    "title": n.title,
                    "lesson": n.lesson,
                    "keywords": n.keywords,
                    "source": n.source_agent,
                    "upvotes": n.upvotes,
                }
                for n in self.hindsight
            ],
        }

    # Backwards compatibility
    @property
    def entries(self) -> list[MemoryEntry]:
        # Return a snapshot so callers iterating outside the lock don't
        # observe mid-mutation state.
        with self._private_lock:
            return list(self.private)
