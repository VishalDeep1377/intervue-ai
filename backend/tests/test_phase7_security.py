"""Phase 7 security, Redis, WS-ticket, rate-limit, expiration, and RLS tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import jwt
from redis.exceptions import ConnectionError as RedisConnectionError

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings
from app.main import create_app
from app.services.auth import verify_bearer_token
from app.services.context_manager import ContextTurn, SessionContext
from app.services.redis_store import RateLimiter, RedisContextStore, WSTicketStore
from app.services.session_manager import SessionManager


class FakeRedis:
    """In-memory mock of redis.Redis for deterministic Redis store & failure tests."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.kv: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    def ping(self) -> bool:
        if self.fail:
            raise RedisConnectionError("Redis down")
        return True

    def get(self, key: str) -> str | None:
        if self.fail:
            raise RedisConnectionError("Redis down")
        return self.kv.get(key)

    def setex(self, key: str, ttl: int, val: str) -> bool:
        if self.fail:
            raise RedisConnectionError("Redis down")
        self.kv[key] = val
        self.ttls[key] = ttl
        return True

    def getdel(self, key: str) -> str | None:
        if self.fail:
            raise RedisConnectionError("Redis down")
        return self.kv.pop(key, None)

    def delete(self, key: str) -> int:
        if self.fail:
            raise RedisConnectionError("Redis down")
        return 1 if self.kv.pop(key, None) is not None else 0

    def incr(self, key: str) -> int:
        if self.fail:
            raise RedisConnectionError("Redis down")
        val = int(self.kv.get(key, "0")) + 1
        self.kv[key] = str(val)
        return val

    def expire(self, key: str, ttl: int) -> bool:
        self.ttls[key] = ttl
        return True


class Phase7SecurityTests(unittest.TestCase):
    def test_jwt_expiration_issuer_and_prod_demo_guard(self) -> None:
        secret = "test-super-secret-jwt-key-32-bytes!"
        settings = Settings(
            environment="production",
            NEXT_PUBLIC_DEMO_MODE=True,
            NEXT_PUBLIC_SUPABASE_URL="https://example.supabase.co",
            SUPABASE_JWT_SECRET=secret,
        )

        # Demo bypass forbidden in production
        with self.assertRaises(HTTPException) as ctx:
            verify_bearer_token(None, settings)
        self.assertEqual(ctx.exception.status_code, 503)

        # Expired token rejected
        expired = jwt.encode(
            {
                "sub": "u1",
                "aud": "authenticated",
                "iss": "https://example.supabase.co/auth/v1",
                "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )
        with self.assertRaises(HTTPException) as ctx:
            verify_bearer_token(expired, settings)
        self.assertEqual(ctx.exception.status_code, 401)
        self.assertEqual(ctx.exception.detail["code"], "TOKEN_EXPIRED")

        # Wrong issuer rejected
        wrong_iss = jwt.encode(
            {
                "sub": "u1",
                "aud": "authenticated",
                "iss": "https://evil.example/auth/v1",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )
        with self.assertRaises(HTTPException) as ctx:
            verify_bearer_token(wrong_iss, settings)
        self.assertEqual(ctx.exception.status_code, 401)

        # Valid token accepted
        valid = jwt.encode(
            {
                "sub": "u1",
                "aud": "authenticated",
                "iss": "https://example.supabase.co/auth/v1",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )
        user = verify_bearer_token(valid, settings)
        self.assertEqual(user.user_id, "u1")

    def test_ws_ticket_single_use_and_session_binding(self) -> None:
        fake_redis = FakeRedis()
        store = WSTicketStore(client=fake_redis, ttl_seconds=60)  # type: ignore[arg-type]
        ticket = store.issue(session_id="cop_1", user_id="u1")

        # Wrong session_id cannot consume
        self.assertIsNone(store.consume(ticket=ticket, session_id="cop_other"))
        # Already consumed by getdel -> replay fails
        ticket2 = store.issue(session_id="cop_1", user_id="u1")
        self.assertEqual(store.consume(ticket=ticket2, session_id="cop_1"), "u1")
        self.assertIsNone(store.consume(ticket=ticket2, session_id="cop_1"))

    def test_redis_context_store_ttl_and_failure_resilience(self) -> None:
        fake_redis = FakeRedis()
        store = RedisContextStore(fake_redis, ttl_seconds=1200)  # type: ignore[arg-type]
        ctx = SessionContext(
            session_id="cop_r1",
            user_id="u1",
            turns=[
                ContextTurn(
                    question_id="q1",
                    question_text="Explain Redis TTL?",
                    category="Database",
                    topic="Caching",
                    intent="conceptual_explanation",
                    is_follow_up=False,
                )
            ],
        )
        store.save(ctx)
        self.assertEqual(fake_redis.ttls["intervue:ctx:cop_r1"], 1200)
        loaded = store.get("cop_r1")
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.turns[0].question_text, "Explain Redis TTL?")

        # Simulate Redis disconnection: must not crash
        fake_redis.fail = True
        self.assertIsNone(store.get("cop_r1"))
        self.assertFalse(store.delete("cop_r1"))

    def test_session_expiration_rejected(self) -> None:
        mgr = SessionManager(ttl_seconds=60)
        sess = mgr.create_session(
            user_id="u1",
            target_role="SDE",
            audio_source="microphone",
            consent_acknowledged=True,
        )
        sess.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.assertIsNone(mgr.get_owned_session(sess.session_id, "u1"))

    def test_rate_limiter_enforces_limit_and_returns_429_on_api(self) -> None:
        rl = RateLimiter()
        for _ in range(3):
            self.assertTrue(rl.allow(scope="test", key="u1", limit=3, window_seconds=60))
        self.assertFalse(rl.allow(scope="test", key="u1", limit=3, window_seconds=60))

        secret = "test-super-secret-jwt-key-32-bytes!"
        settings = Settings(
            NEXT_PUBLIC_DEMO_MODE=False,
            SUPABASE_JWT_SECRET=secret,
            rate_limit_session_create_per_min=2,
        )
        token = jwt.encode(
            {
                "sub": "user-rl-api",
                "aud": "authenticated",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )

        with (
            patch("app.api.sessions.get_settings", return_value=settings),
            patch("app.api.sessions._rate_limiter", RateLimiter()),
        ):
            app = create_app()
            app.dependency_overrides[get_settings] = lambda: settings
            client = TestClient(app)

            for _ in range(2):
                r = client.post(
                    "/api/v1/copilot/sessions",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": True},
                )
                self.assertEqual(r.status_code, 201)
                sid = r.json()["data"]["session_id"]
                client.delete(
                    f"/api/v1/copilot/sessions/{sid}",
                    headers={"Authorization": f"Bearer {token}"},
                )

            r3 = client.post(
                "/api/v1/copilot/sessions",
                headers={"Authorization": f"Bearer {token}"},
                json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": True},
            )
            self.assertEqual(r3.status_code, 429)
            self.assertEqual(r3.json()["detail"]["code"], "RATE_LIMIT_EXCEEDED")

            obs = client.get(
                "/api/v1/copilot/observability",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(obs.status_code, 200)
            self.assertGreaterEqual(obs.json()["data"]["rate_limit_hits"], 1)

    def test_rls_migration_hardens_audit_and_webhook_tables(self) -> None:
        sql = (REPO_ROOT / "supabase" / "migrations" / "0002_security_and_billing_hardening.sql").read_text(
            encoding="utf-8"
        )
        self.assertIn("alter table public.audit_events enable row level security", sql)
        self.assertIn("alter table public.billing_webhook_events enable row level security", sql)
        self.assertIn("fulfill_razorpay_payment", sql)
        self.assertIn("revoke all on function public.fulfill_razorpay_payment", sql)


if __name__ == "__main__":
    unittest.main()
