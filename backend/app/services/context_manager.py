"""Session-isolated ContextManager with sliding window and Redis-ready store interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(slots=True)
class ContextTurn:
    """Single question/answer turn stored in a session's sliding context window."""

    question_id: str
    question_text: str
    category: str
    topic: str
    intent: str
    is_follow_up: bool
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    answer_summary: str | None = None


@dataclass(slots=True)
class SessionContext:
    """Isolated per-session conversation context."""

    session_id: str
    user_id: str
    turns: list[ContextTurn] = field(default_factory=list)


class ContextStore(ABC):
    """Abstract storage backend for session context (in-memory now, Redis-ready later)."""

    @abstractmethod
    def get(self, session_id: str) -> SessionContext | None:
        """Retrieve context by session ID."""

    @abstractmethod
    def save(self, context: SessionContext) -> None:
        """Persist updated session context."""

    @abstractmethod
    def delete(self, session_id: str) -> bool:
        """Delete session context completely."""


class InMemoryContextStore(ContextStore):
    """Process-local in-memory context store."""

    def __init__(self) -> None:
        self._data: dict[str, SessionContext] = {}

    def get(self, session_id: str) -> SessionContext | None:
        return self._data.get(session_id)

    def save(self, context: SessionContext) -> None:
        self._data[context.session_id] = context

    def delete(self, session_id: str) -> bool:
        return self._data.pop(session_id, None) is not None


class ContextManager:
    """Maintains bounded, strictly isolated sliding-window context per session."""

    def __init__(
        self,
        *,
        store: ContextStore | None = None,
        max_turns: int = 8,
        max_total_chars: int = 8000,
    ) -> None:
        self._store = store or InMemoryContextStore()
        self._max_turns = max_turns
        self._max_total_chars = max_total_chars

    def get_context(self, session_id: str, user_id: str) -> list[ContextTurn]:
        """Return turns for an owned session; never leaks across users or sessions."""
        ctx = self._store.get(session_id)
        if ctx is None or ctx.user_id != user_id:
            return []
        return list(ctx.turns)

    def get_last_turn(self, session_id: str, user_id: str) -> ContextTurn | None:
        turns = self.get_context(session_id, user_id)
        return turns[-1] if turns else None

    def add_question(
        self,
        *,
        session_id: str,
        user_id: str,
        turn: ContextTurn,
    ) -> list[ContextTurn]:
        """Append a classified question turn and enforce sliding-window retention limits."""
        ctx = self._store.get(session_id)
        if ctx is None:
            ctx = SessionContext(session_id=session_id, user_id=user_id)
        elif ctx.user_id != user_id:
            raise PermissionError("Cross-session context access is forbidden.")

        ctx.turns.append(turn)

        # Enforce turn count limit
        if len(ctx.turns) > self._max_turns:
            ctx.turns = ctx.turns[-self._max_turns :]

        # Enforce character budget retention limit
        while len(ctx.turns) > 1 and self._total_chars(ctx.turns) > self._max_total_chars:
            ctx.turns.pop(0)

        self._store.save(ctx)
        return list(ctx.turns)

    def reset_context(self, session_id: str, user_id: str) -> bool:
        """Clear turns for an owned session while keeping the session alive."""
        ctx = self._store.get(session_id)
        if ctx is None or ctx.user_id != user_id:
            return False
        ctx.turns.clear()
        self._store.save(ctx)
        return True

    def update_answer(
        self,
        *,
        session_id: str,
        user_id: str,
        question_id: str,
        answer_summary: str,
    ) -> bool:
        """Attach a bounded answer summary to an existing turn for follow-up context."""
        ctx = self._store.get(session_id)
        if ctx is None or ctx.user_id != user_id:
            return False
        for turn in reversed(ctx.turns):
            if turn.question_id == question_id:
                turn.answer_summary = answer_summary[:800]
                self._store.save(ctx)
                return True
        return False

    def delete_context(self, session_id: str, user_id: str) -> bool:
        """Completely delete context for an owned session."""
        ctx = self._store.get(session_id)
        if ctx is None or ctx.user_id != user_id:
            return False
        return self._store.delete(session_id)

    @staticmethod
    def _total_chars(turns: list[ContextTurn]) -> int:
        return sum(len(t.question_text) + len(t.answer_summary or "") for t in turns)
