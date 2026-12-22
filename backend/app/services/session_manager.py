"""Session lifecycle manager with TTL expiration, Redis support, and owner-scoped checks."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Literal
from uuid import uuid4

import redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

SessionStatus = Literal["created", "active", "paused", "stopped", "deleted", "expired"]
AudioSource = Literal["tab_audio", "microphone", "mixed"]


@dataclass(slots=True)
class CopilotSession:
    """Represents a single consented real-time copilot session."""

    session_id: str
    user_id: str
    target_role: str
    audio_source: AudioSource
    consent_acknowledged: bool
    retain_transcript: bool = False
    status: SessionStatus = "created"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc) + timedelta(seconds=5400)
    )
    ended_at: datetime | None = None
    last_metrics: dict[str, object] = field(default_factory=dict)

    def is_expired(self) -> bool:
        return datetime.now(timezone.utc) >= self.expires_at


class SessionManager:
    """Manages active copilot sessions with TTL expiration and optional Redis persistence."""

    def __init__(
        self,
        *,
        redis_client: redis.Redis | None = None,
        ttl_seconds: int = 5400,
        fail_closed: bool = False,
    ) -> None:
        self._sessions: dict[str, CopilotSession] = {}
        self._redis = redis_client
        self._ttl = ttl_seconds
        self._fail_closed = fail_closed

    @staticmethod
    def _rkey(session_id: str) -> str:
        return f"intervue:sess:{session_id}"

    @staticmethod
    def _user_active_key(user_id: str) -> str:
        return f"intervue:user_active:{user_id}"

    def _persist(self, session: CopilotSession) -> None:
        self._sessions[session.session_id] = session
        if self._redis is None:
            if self._fail_closed:
                from app.services.redis_store import RedisUnavailableError

                raise RedisUnavailableError("Redis is required for session persistence in production.")
            return
        payload = {
            "session_id": session.session_id,
            "user_id": session.user_id,
            "target_role": session.target_role,
            "audio_source": session.audio_source,
            "consent_acknowledged": session.consent_acknowledged,
            "retain_transcript": session.retain_transcript,
            "status": session.status,
            "created_at": session.created_at.isoformat(),
            "expires_at": session.expires_at.isoformat(),
            "ended_at": session.ended_at.isoformat() if session.ended_at else None,
            "last_metrics": session.last_metrics,
        }
        try:
            self._redis.setex(self._rkey(session.session_id), self._ttl, json.dumps(payload))
            if session.status in ("active", "paused"):
                self._redis.setex(self._user_active_key(session.user_id), self._ttl, session.session_id)
            else:
                cur = self._redis.get(self._user_active_key(session.user_id))
                if cur == session.session_id:
                    self._redis.delete(self._user_active_key(session.user_id))
        except RedisError as exc:
            if self._fail_closed:
                from app.services.redis_store import RedisUnavailableError

                raise RedisUnavailableError("Redis unavailable for session persistence.") from exc
            logger.warning("Redis persist failed for session %s: %s", session.session_id, exc)

    def _load(self, session_id: str) -> CopilotSession | None:
        if not self._fail_closed:
            local = self._sessions.get(session_id)
            if local is not None:
                return local
        if self._redis is None:
            if self._fail_closed:
                from app.services.redis_store import RedisUnavailableError

                raise RedisUnavailableError("Redis is required for session persistence in production.")
            return None
        try:
            raw = self._redis.get(self._rkey(session_id))
        except RedisError as exc:
            if self._fail_closed:
                from app.services.redis_store import RedisUnavailableError

                raise RedisUnavailableError("Redis unavailable for session lookup.") from exc
            logger.warning("Redis load failed for session %s: %s", session_id, exc)
            return None
        if not raw or not isinstance(raw, str):
            return None
        d = json.loads(raw)
        session = CopilotSession(
            session_id=d["session_id"],
            user_id=d["user_id"],
            target_role=d["target_role"],
            audio_source=d["audio_source"],
            consent_acknowledged=bool(d["consent_acknowledged"]),
            retain_transcript=bool(d.get("retain_transcript", False)),
            status=d["status"],
            created_at=datetime.fromisoformat(d["created_at"]),
            expires_at=datetime.fromisoformat(d["expires_at"]),
            ended_at=datetime.fromisoformat(d["ended_at"]) if d.get("ended_at") else None,
            last_metrics=d.get("last_metrics", {}),
        )
        self._sessions[session_id] = session
        return session

    def has_active_session(self, user_id: str) -> bool:
        if self._redis is not None:
            try:
                active_sid = self._redis.get(self._user_active_key(user_id))
                if isinstance(active_sid, str) and active_sid:
                    sess = self._load(active_sid)
                    if sess and not sess.is_expired() and sess.status in ("active", "paused"):
                        return True
            except RedisError:
                pass
        return any(
            s.user_id == user_id and not s.is_expired() and s.status in ("active", "paused")
            for s in self._sessions.values()
        )

    def active_session_count(self) -> int:
        return sum(
            1
            for s in self._sessions.values()
            if not s.is_expired() and s.status in ("active", "paused")
        )

    def create_session(
        self,
        *,
        user_id: str,
        target_role: str,
        audio_source: AudioSource,
        consent_acknowledged: bool,
        retain_transcript: bool = False,
    ) -> CopilotSession:
        if not consent_acknowledged:
            raise ValueError("Explicit audio capture consent is required before creating a session.")
        if self.has_active_session(user_id):
            raise RuntimeError("An active copilot session is already running for this user.")
        session_id = f"cop_{uuid4().hex[:16]}"
        now = datetime.now(timezone.utc)
        session = CopilotSession(
            session_id=session_id,
            user_id=user_id,
            target_role=target_role,
            audio_source=audio_source,
            consent_acknowledged=consent_acknowledged,
            retain_transcript=retain_transcript,
            created_at=now,
            expires_at=now + timedelta(seconds=self._ttl),
        )
        self._persist(session)
        return session

    def get_owned_session(self, session_id: str, user_id: str) -> CopilotSession | None:
        session = self._load(session_id)
        if session is None or session.user_id != user_id or session.status in ("deleted", "expired"):
            return None
        if session.is_expired():
            session.status = "expired"
            self._persist(session)
            return None
        return session

    def mark_active(self, session_id: str, user_id: str) -> CopilotSession | None:
        session = self.get_owned_session(session_id, user_id)
        if session is not None and session.status not in ("stopped", "deleted", "expired"):
            session.status = "active"
            self._persist(session)
        return session

    def mark_paused(self, session_id: str, user_id: str) -> CopilotSession | None:
        session = self.get_owned_session(session_id, user_id)
        if session is not None and session.status == "active":
            session.status = "paused"
            self._persist(session)
        return session

    def stop_session(
        self,
        session_id: str,
        user_id: str,
        *,
        metrics: dict[str, object] | None = None,
    ) -> CopilotSession | None:
        session = self.get_owned_session(session_id, user_id)
        if session is None:
            return None
        session.status = "stopped"
        session.ended_at = datetime.now(timezone.utc)
        if metrics is not None:
            session.last_metrics = metrics
        self._persist(session)
        return session

    def delete_session(self, session_id: str, user_id: str) -> bool:
        session = self.get_owned_session(session_id, user_id)
        if session is None:
            return False
        session.status = "deleted"
        session.ended_at = datetime.now(timezone.utc)
        self._sessions.pop(session_id, None)
        if self._redis is not None:
            try:
                self._redis.delete(self._rkey(session_id))
                cur = self._redis.get(self._user_active_key(user_id))
                if cur == session_id:
                    self._redis.delete(self._user_active_key(user_id))
            except RedisError:
                pass
        return True
