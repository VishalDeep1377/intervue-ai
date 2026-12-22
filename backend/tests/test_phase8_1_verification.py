"""Phase 8.1 staging verification tests: access-log arg redaction, fail-closed SessionManager, concurrent ticket replay, and Cache-Control."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import jwt

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings
from app.main import SecretRedactionFilter, create_app
from app.services.redis_store import RedisUnavailableError, WSTicketStore
from app.services.session_manager import SessionManager
from test_phase7_security import FakeRedis


class Phase81StagingVerificationTests(unittest.TestCase):
    def test_access_log_args_redacted_for_tickets_and_tokens(self) -> None:
        f = SecretRedactionFilter()
        rec = logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname="",
            lineno=1,
            msg='%s - "%s %s HTTP/%s" %d',
            args=("127.0.0.1:50000", "GET", "/ws/copilot/cop_1?ticket=wst_secret999", "1.1", 101),
            exc_info=None,
        )
        f.filter(rec)
        formatted = rec.getMessage()
        self.assertNotIn("wst_secret999", formatted)
        self.assertIn("ticket=[REDACTED]", formatted)

    def test_session_manager_fail_closed_in_production_on_redis_outage(self) -> None:
        failing_redis = FakeRedis(fail=True)
        mgr = SessionManager(redis_client=failing_redis, fail_closed=True)  # type: ignore[arg-type]
        with self.assertRaises(RedisUnavailableError):
            mgr.create_session(
                user_id="u1",
                target_role="SDE",
                audio_source="microphone",
                consent_acknowledged=True,
            )
        with self.assertRaises(RedisUnavailableError):
            mgr.get_owned_session("cop_1", "u1")

    def test_concurrent_ws_ticket_replay_allows_only_one_consumer(self) -> None:
        fake_redis = FakeRedis()
        store = WSTicketStore(client=fake_redis, ttl_seconds=60, fail_closed=True)  # type: ignore[arg-type]
        ticket = store.issue(session_id="cop_conc", user_id="u_owner")

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(
                pool.map(lambda _: store.consume(ticket=ticket, session_id="cop_conc"), range(8))
            )

        winners = [r for r in results if r == "u_owner"]
        self.assertEqual(len(winners), 1)
        self.assertEqual(results.count(None), 7)

    def test_api_responses_include_cache_control_no_store(self) -> None:
        secret = "test-super-secret-jwt-key-32-bytes!"
        settings = Settings(NEXT_PUBLIC_DEMO_MODE=False, SUPABASE_JWT_SECRET=secret)
        token = jwt.encode(
            {
                "sub": "u-cache",
                "aud": "authenticated",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )
        with patch("app.api.sessions.get_settings", return_value=settings):
            app = create_app()
            app.dependency_overrides[get_settings] = lambda: settings
            client = TestClient(app)
            res = client.get(
                "/api/v1/copilot/observability",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("Cache-Control"), "no-store")


if __name__ == "__main__":
    unittest.main()
