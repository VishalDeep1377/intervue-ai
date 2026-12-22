"""Phase 6 internal pipeline benchmarks (p50/p95/p99) and reliability tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
import struct
import sys
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import jwt

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings
from app.main import create_app
from app.providers.base import LLMMessage, LLMProvider, LLMStreamConfig, STTProvider, TranscriptEvent
from app.providers.llm_common import LLMProviderError
from app.providers.registry import ProviderRegistry, get_shared_http_client
from app.services.answer_generator import AnswerGenerationService
from app.services.audio_service import AudioService
from app.services.context_manager import ContextManager, ContextTurn
from app.services.question_classifier import QuestionClassifier
from app.services.transcription_service import _normalize_question


def percentile(sorted_vals: list[float], p: float) -> float:
    idx = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def make_pcm_frame(amplitude: int = 1200, samples: int = 1600) -> bytes:
    return struct.pack("<" + "h" * samples, *([amplitude] * samples))


class Phase6BenchmarkAndReliabilityTests(unittest.TestCase):
    def test_shared_http_client_reused_across_providers(self) -> None:
        settings = Settings(AI_API_KEY="k1", GEMINI_API_KEY="k2")
        reg = ProviderRegistry(settings)
        p1 = reg.get_llm_provider(use_fallback=False)
        p2 = reg.get_llm_provider(use_fallback=False)
        g1 = reg.get_llm_provider(use_fallback=True)
        shared = get_shared_http_client()
        self.assertIs(p1._client, shared)  # type: ignore[attr-defined]
        self.assertIs(p2._client, shared)  # type: ignore[attr-defined]
        self.assertIs(g1._client, shared)  # type: ignore[attr-defined]

    def test_question_dedup_normalizes_punctuation(self) -> None:
        self.assertEqual(
            _normalize_question("Explain   ACID properties?"),
            _normalize_question("explain acid properties."),
        )

    def test_duplicate_active_session_rejected_with_409_and_error_recovers(self) -> None:
        secret = "test-super-secret-jwt-key-32-bytes!"
        settings = Settings(NEXT_PUBLIC_DEMO_MODE=False, SUPABASE_JWT_SECRET=secret)
        token = jwt.encode(
            {
                "sub": "user-p6",
                "aud": "authenticated",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )

        class MockSTT(STTProvider):
            name = "mock-stt"

            def __init__(self) -> None:
                self._q: asyncio.Queue[TranscriptEvent | None] = asyncio.Queue()
                self._n = 0

            async def connect(self, *, sample_rate: int = 16000, keyterms: list[str] | None = None) -> None:
                return

            async def send_audio(self, pcm_chunk: bytes) -> None:
                self._n += 1
                if self._n == 1:
                    await self._q.put(
                        TranscriptEvent(
                            text="How does consistent hashing work?",
                            is_final=True,
                            speech_final=True,
                        )
                    )

            async def receive_events(self) -> AsyncIterator[TranscriptEvent]:
                while True:
                    item = await self._q.get()
                    if item is None:
                        break
                    yield item

            async def close(self) -> None:
                await self._q.put(None)

        class AlwaysFailLLM(LLMProvider):
            name = "openai"
            model = "gpt-4.1-mini"

            async def stream_completion(
                self,
                messages: list[LLMMessage],
                config: LLMStreamConfig | None = None,
            ) -> AsyncIterator[str]:
                raise LLMProviderError("Simulated upstream outage")
                yield ""  # pragma: no cover

            async def healthcheck(self) -> bool:
                return False

        class FakeRegistry:
            def __init__(self, _s: Settings) -> None:
                pass

            def get_stt_provider(self) -> STTProvider:
                return MockSTT()

            def get_llm_provider(self, *, use_fallback: bool = False) -> LLMProvider:
                return AlwaysFailLLM()

        with (
            patch("app.api.sessions.get_settings", return_value=settings),
            patch("app.api.sessions.get_provider_registry", side_effect=lambda s: FakeRegistry(s)),
        ):
            app = create_app()
            app.dependency_overrides[get_settings] = lambda: settings
            client = TestClient(app)

            s1 = client.post(
                "/api/v1/copilot/sessions",
                headers={"Authorization": f"Bearer {token}"},
                json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": True},
            )
            self.assertEqual(s1.status_code, 201)
            sid = s1.json()["data"]["session_id"]

            with client.websocket_connect(f"/ws/copilot/{sid}?token={token}") as ws:
                ws.receive_json()  # status.connection

                # Duplicate active session rejected while WS is active
                dup = client.post(
                    "/api/v1/copilot/sessions",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": True},
                )
                self.assertEqual(dup.status_code, 409)

                ws.send_bytes(make_pcm_frame())
                events = []
                saw_error = False
                for _ in range(15):
                    evt = ws.receive_json()
                    events.append(evt)
                    if evt.get("type") == "answer.error":
                        saw_error = True
                    if saw_error and evt.get("type") == "status.processing" and evt.get("stage") == "ready":
                        break

                types = [e["type"] for e in events]
                self.assertIn("answer.error", types)
                self.assertEqual(events[-1]["type"], "status.processing")
                self.assertEqual(events[-1]["stage"], "ready")

                ws.send_json({"type": "control.stop"})

            client.delete(
                f"/api/v1/copilot/sessions/{sid}",
                headers={"Authorization": f"Bearer {token}"},
            )

    def test_internal_pipeline_p50_p95_p99_benchmark(self) -> None:
        audio_svc = AudioService(sample_rate=16000)
        classifier = QuestionClassifier()
        ctx_mgr = ContextManager(max_turns=8)
        ans_svc = AnswerGenerationService(
            registry=ProviderRegistry(Settings()),
            context_manager=ctx_mgr,
        )
        pcm = make_pcm_frame()
        questions = [
            "Explain the difference between authentication and authorization?",
            "How does binary search achieve O(log n) time complexity?",
            "Design a distributed rate limiter using Redis.",
            "Tell me about a time you handled a production outage.",
        ]

        n = 200
        audio_ms: list[float] = []
        cls_ms: list[float] = []
        ctx_ms: list[float] = []
        prompt_ms: list[float] = []

        for i in range(n):
            q = questions[i % len(questions)]

            t0 = time.perf_counter()
            audio_svc.process_chunk(pcm)
            audio_ms.append((time.perf_counter() - t0) * 1000.0)

            t1 = time.perf_counter()
            res = classifier.classify(q, has_prior_context=(i > 0))
            cls_ms.append((time.perf_counter() - t1) * 1000.0)

            t2 = time.perf_counter()
            turns = ctx_mgr.add_question(
                session_id="bench_s",
                user_id="bench_u",
                turn=ContextTurn(
                    question_id=f"q_{i}",
                    question_text=res.sanitized_text,
                    category=res.category,
                    topic=res.topic,
                    intent=res.intent,
                    is_follow_up=res.is_follow_up,
                ),
            )
            ctx_ms.append((time.perf_counter() - t2) * 1000.0)

            t3 = time.perf_counter()
            ans_svc.build_messages(
                question_text=res.sanitized_text,
                category=res.category,
                topic=res.topic,
                intent=res.intent,
                target_role="Software Engineer",
                prior_turns=turns,
                mode="concise",
            )
            prompt_ms.append((time.perf_counter() - t3) * 1000.0)

        for name, series in (
            ("audio_frame_validation", audio_ms),
            ("question_classification", cls_ms),
            ("context_update", ctx_ms),
            ("prompt_assembly", prompt_ms),
        ):
            s = sorted(series)
            print(
                f"\n[Phase6 Benchmark N={n}] {name}: "
                f"p50={percentile(s, 50):.4f}ms p95={percentile(s, 95):.4f}ms p99={percentile(s, 99):.4f}ms"
            )
            self.assertLess(percentile(s, 99), 5.0)


if __name__ == "__main__":
    unittest.main()
