"""Redis-backed ContextStore, WS ticket store, and distributed rate limiter with safe fallbacks."""

from __future__ import annotations

from datetime import datetime
import json
import logging
import time
from uuid import uuid4

import redis
from redis.exceptions import RedisError

from app.services.context_manager import ContextStore, ContextTurn, SessionContext

logger = logging.getLogger(__name__)


def build_redis_client(redis_url: str) -> redis.Redis | None:
    """Create a Redis client with short timeouts, or None if unconfigured."""
    if not redis_url:
        return None
    return redis.Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=1.5,
        socket_timeout=1.5,
    )


def check_redis_health(client: redis.Redis | None) -> dict[str, object]:
    """Return non-secret Redis connectivity status."""
    if client is None:
        return {"configured": False, "status": "in_memory_fallback"}
    try:
        ok = bool(client.ping())
        return {"configured": True, "status": "ok" if ok else "unreachable"}
    except RedisError:
        return {"configured": True, "status": "degraded"}


class RedisContextStore(ContextStore):
    """Redis-backed ContextStore with TTL expiration and safe error handling."""

    def __init__(self, client: redis.Redis, *, ttl_seconds: int = 5400) -> None:
        self._client = client
        self._ttl = ttl_seconds

    @staticmethod
    def _key(session_id: str) -> str:
        return f"intervue:ctx:{session_id}"

    def get(self, session_id: str) -> SessionContext | None:
        try:
            raw = self._client.get(self._key(session_id))
        except RedisError as exc:
            logger.warning("Redis read failed for context %s: %s", session_id, exc)
            return None
        if not raw or not isinstance(raw, str):
            return None
        data = json.loads(raw)
        turns = [
            ContextTurn(
                question_id=t["question_id"],
                question_text=t["question_text"],
                category=t["category"],
                topic=t["topic"],
                intent=t["intent"],
                is_follow_up=bool(t["is_follow_up"]),
                timestamp=datetime.fromisoformat(t["timestamp"]),
                answer_summary=t.get("answer_summary"),
            )
            for t in data.get("turns", [])
        ]
        return SessionContext(
            session_id=data["session_id"],
            user_id=data["user_id"],
            turns=turns,
        )

    def save(self, context: SessionContext) -> None:
        payload = {
            "session_id": context.session_id,
            "user_id": context.user_id,
            "turns": [
                {
                    "question_id": t.question_id,
                    "question_text": t.question_text,
                    "category": t.category,
                    "topic": t.topic,
                    "intent": t.intent,
                    "is_follow_up": t.is_follow_up,
                    "timestamp": t.timestamp.isoformat(),
                    "answer_summary": t.answer_summary,
                }
                for t in context.turns
            ],
        }
        try:
            self._client.setex(self._key(context.session_id), self._ttl, json.dumps(payload))
        except RedisError as exc:
            logger.warning("Redis save failed for context %s: %s", context.session_id, exc)

    def delete(self, session_id: str) -> bool:
        try:
            return bool(self._client.delete(self._key(session_id)))
        except RedisError as exc:
            logger.warning("Redis delete failed for context %s: %s", session_id, exc)
            return False


class RedisUnavailableError(RuntimeError):
    """Raised when Redis is required (fail-closed production mode) and unreachable."""


class WSTicketStore:
    """Single-use, short-lived WebSocket ticket store (avoids exposing JWTs in WS URLs)."""

    def __init__(
        self,
        client: redis.Redis | None = None,
        *,
        ttl_seconds: int = 60,
        fail_closed: bool = False,
    ) -> None:
        self._client = client
        self._ttl = ttl_seconds
        self._fail_closed = fail_closed
        self._local: dict[str, tuple[str, str, float]] = {}

    def issue(self, *, session_id: str, user_id: str) -> str:
        ticket = f"wst_{uuid4().hex}"
        if self._client is not None:
            try:
                self._client.setex(
                    f"intervue:wst:{ticket}",
                    self._ttl,
                    json.dumps({"session_id": session_id, "user_id": user_id}),
                )
                return ticket
            except RedisError as exc:
                if self._fail_closed:
                    raise RedisUnavailableError("Redis unavailable for WS ticket issuance.") from exc
                logger.warning("Redis ticket issue failed, falling back to local: %s", exc)
        elif self._fail_closed:
            raise RedisUnavailableError("Redis is required for WS ticket issuance in production.")

        self._local[ticket] = (session_id, user_id, time.monotonic() + self._ttl)
        return ticket

    def consume(self, *, ticket: str, session_id: str) -> str | None:
        """Consume a single-use ticket and return owning user_id if valid."""
        if not ticket:
            return None

        if self._client is not None:
            key = f"intervue:wst:{ticket}"
            try:
                raw = self._client.getdel(key)
                if raw and isinstance(raw, str):
                    data = json.loads(raw)
                    if data.get("session_id") == session_id:
                        return str(data.get("user_id"))
                return None
            except RedisError as exc:
                if self._fail_closed:
                    return None
                logger.warning("Redis ticket consume failed: %s", exc)
        elif self._fail_closed:
            return None

        entry = self._local.pop(ticket, None)
        if entry is None:
            return None
        stored_sid, user_id, expires_at = entry
        if time.monotonic() > expires_at or stored_sid != session_id:
            return None
        return user_id


class RateLimiter:
    """Fixed-window per-key rate limiter backed by Redis with fail-closed production mode."""

    def __init__(
        self,
        client: redis.Redis | None = None,
        *,
        fail_closed: bool = False,
    ) -> None:
        self._client = client
        self._fail_closed = fail_closed
        self._local: dict[str, tuple[int, float]] = {}

    def allow(self, *, scope: str, key: str, limit: int, window_seconds: int = 60) -> bool:
        bucket_id = f"intervue:rl:{scope}:{key}"
        if self._client is not None:
            try:
                count = int(self._client.incr(bucket_id))
                if count == 1:
                    self._client.expire(bucket_id, window_seconds)
                return count <= limit
            except RedisError as exc:
                if self._fail_closed:
                    raise RedisUnavailableError("Redis unavailable for rate limiting.") from exc
                logger.warning("Redis rate-limit check failed, falling back to local: %s", exc)
        elif self._fail_closed:
            raise RedisUnavailableError("Redis is required for rate limiting in production.")

        now = time.monotonic()
        count, reset_at = self._local.get(bucket_id, (0, now + window_seconds))
        if now > reset_at:
            count = 0
            reset_at = now + window_seconds
        count += 1
        self._local[bucket_id] = (count, reset_at)
        return count <= limit
