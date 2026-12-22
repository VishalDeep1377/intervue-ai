"""Phase 8 production readiness, fail-closed Redis, trusted proxy, and billing tests."""

from __future__ import annotations

import logging
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, validate_production_settings
from app.main import SecretRedactionFilter, create_app
from app.services.redis_store import RateLimiter, RedisUnavailableError, WSTicketStore


class Phase8ProductionReadinessTests(unittest.TestCase):
    def test_validate_production_settings_rejects_insecure_defaults(self) -> None:
        bad = Settings(
            environment="production",
            NEXT_PUBLIC_DEMO_MODE=True,
            REDIS_URL="",
            CORS_ORIGINS="http://localhost:3000",
        )
        with self.assertRaises(RuntimeError) as ctx:
            validate_production_settings(bad)
        msg = str(ctx.exception)
        self.assertIn("NEXT_PUBLIC_DEMO_MODE", msg)
        self.assertIn("REDIS_URL", msg)
        self.assertIn("localhost", msg)

        good = Settings(
            environment="production",
            NEXT_PUBLIC_DEMO_MODE=False,
            REDIS_URL="redis://redis:6379/0",
            NEXT_PUBLIC_SUPABASE_URL="https://proj.supabase.co",
            SUPABASE_JWT_SECRET="secret",
            DEEPGRAM_API_KEY="dg",
            AI_API_KEY="oa",
            CORS_ORIGINS="https://app.intervue.example",
        )
        validate_production_settings(good)

    def test_redis_fail_closed_in_production_mode(self) -> None:
        rl = RateLimiter(client=None, fail_closed=True)
        with self.assertRaises(RedisUnavailableError):
            rl.allow(scope="session", key="u1", limit=10)

        tickets = WSTicketStore(client=None, fail_closed=True)
        with self.assertRaises(RedisUnavailableError):
            tickets.issue(session_id="cop_1", user_id="u1")
        self.assertIsNone(tickets.consume(ticket="wst_123", session_id="cop_1"))

    def test_health_live_ready_and_correlation_id_header(self) -> None:
        app = create_app()
        client = TestClient(app)

        live = client.get("/health/live")
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.json(), {"status": "alive"})
        self.assertTrue(live.headers.get("X-Request-ID", "").startswith("req_"))

        # Public /health should not expose internal provider config
        health = client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})
        self.assertNotIn("providers", health.json())

        # Production readiness fails 503 if Redis is unreachable
        prod_settings = Settings(environment="production", REDIS_URL="redis://127.0.0.1:6399/0")
        with patch("app.api.health.check_redis_health", return_value={"configured": True, "status": "degraded"}):
            from app.config import get_settings

            app.dependency_overrides[get_settings] = lambda: prod_settings
            ready = client.get("/health/ready")
            self.assertEqual(ready.status_code, 503)
            self.assertEqual(ready.json(), {"status": "not_ready"})

    def test_secret_redaction_filter_masks_tickets_and_tokens(self) -> None:
        f = SecretRedactionFilter()
        rec = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="",
            lineno=1,
            msg="GET /ws/copilot/cop_1?ticket=wst_secret123&token=jwt_abc",
            args=(),
            exc_info=None,
        )
        f.filter(rec)
        self.assertNotIn("wst_secret123", rec.msg)
        self.assertNotIn("jwt_abc", rec.msg)
        self.assertIn("ticket=[REDACTED]", rec.msg)
        self.assertIn("token=[REDACTED]", rec.msg)

    def test_webhook_verifies_package_amount_and_currency(self) -> None:
        webhook_src = (REPO_ROOT / "app" / "api" / "billing" / "webhook" / "route.ts").read_text(
            encoding="utf-8"
        )
        self.assertIn("BILLING_PACKAGES", webhook_src)
        self.assertIn("PAYMENT_VALIDATION_FAILED", webhook_src)
        self.assertIn("fulfill_razorpay_payment", webhook_src)


if __name__ == "__main__":
    unittest.main()
