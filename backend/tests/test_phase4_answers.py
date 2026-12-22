"""Phase 4 tests for OpenAI/Gemini LLM providers, AnswerGenerationService, fallback, and WS streaming."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import jwt

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings
from app.main import create_app
from app.providers.base import LLMMessage, LLMProvider, LLMStreamConfig, STTProvider, TranscriptEvent
from app.providers.gemini_llm import GeminiLLMProvider
from app.providers.llm_common import (
    LLMInvalidResponseError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.providers.openai_llm import OpenAILLMProvider
from app.services.answer_generator import AnswerGenerationService, build_category_instruction
from app.services.context_manager import ContextManager, ContextTurn


def make_pcm_frame(amplitude: int = 1200, samples: int = 1600) -> bytes:
    return struct.pack("<" + "h" * samples, *([amplitude] * samples))


class MockSSETransport(httpx.AsyncBaseTransport):
    """Mock httpx transport returning SSE lines or error status codes."""

    def __init__(self, *, status_code: int = 200, lines: list[str] | None = None, raise_exc: Exception | None = None) -> None:
        self.status_code = status_code
        self.lines = lines or []
        self.raise_exc = raise_exc

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if self.raise_exc is not None:
            raise self.raise_exc
        body = ("\n".join(self.lines) + "\n").encode("utf-8")
        return httpx.Response(status_code=self.status_code, content=body)


class FakeLLM(LLMProvider):
    def __init__(
        self,
        *,
        name: str,
        model: str,
        tokens: list[str] | None = None,
        fail_with: Exception | None = None,
        delay_s: float = 0.0,
    ) -> None:
        self.name = name
        self.model = model
        self.tokens = tokens or []
        self.fail_with = fail_with
        self.delay_s = delay_s
        self.calls = 0
        self.last_messages: list[LLMMessage] = []

    async def stream_completion(
        self,
        messages: list[LLMMessage],
        config: LLMStreamConfig | None = None,
    ) -> AsyncIterator[str]:
        self.calls += 1
        self.last_messages = messages
        if self.fail_with is not None:
            raise self.fail_with
        for tok in self.tokens:
            if self.delay_s > 0:
                await asyncio.sleep(self.delay_s)
            yield tok

    async def healthcheck(self) -> bool:
        return True


class FakeSTT(STTProvider):
    name = "mock-stt"

    def __init__(self) -> None:
        self._queue: asyncio.Queue[TranscriptEvent | None] = asyncio.Queue()
        self._count = 0

    async def connect(self, *, sample_rate: int = 16000, keyterms: list[str] | None = None) -> None:
        return

    async def send_audio(self, pcm_chunk: bytes) -> None:
        self._count += 1
        if self._count == 1:
            await self._queue.put(
                TranscriptEvent(
                    text="Explain the difference between authentication and authorization?",
                    is_final=True,
                    speech_final=True,
                    confidence=0.98,
                )
            )

    async def receive_events(self) -> AsyncIterator[TranscriptEvent]:
        while True:
            item = await self._queue.get()
            if item is None:
                break
            yield item

    async def close(self) -> None:
        await self._queue.put(None)


class Phase4ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_openai_provider_streams_tokens_and_maps_errors(self) -> None:
        sse = [
            'data: {"choices":[{"delta":{"content":"AuthN "}}]}',
            'data: {"choices":[{"delta":{"content":"verifies identity."}}]}',
            "data: [DONE]",
        ]
        async with httpx.AsyncClient(transport=MockSSETransport(lines=sse)) as client:
            provider = OpenAILLMProvider(api_key="test", model="gpt-4.1-mini", client=client)
            out = [t async for t in provider.stream_completion([LLMMessage(role="user", content="Hi")])]
            self.assertEqual("".join(out), "AuthN verifies identity.")

        async with httpx.AsyncClient(transport=MockSSETransport(status_code=429)) as client:
            provider = OpenAILLMProvider(api_key="test", client=client)
            with self.assertRaises(LLMRateLimitError):
                _ = [t async for t in provider.stream_completion([LLMMessage(role="user", content="Hi")])]

        async with httpx.AsyncClient(transport=MockSSETransport(raise_exc=httpx.ReadTimeout("slow"))) as client:
            provider = OpenAILLMProvider(api_key="test", client=client)
            with self.assertRaises(LLMTimeoutError):
                _ = [t async for t in provider.stream_completion([LLMMessage(role="user", content="Hi")])]

        async with httpx.AsyncClient(transport=MockSSETransport(lines=["data: {bad-json"])) as client:
            provider = OpenAILLMProvider(api_key="test", client=client)
            with self.assertRaises(LLMInvalidResponseError):
                _ = [t async for t in provider.stream_completion([LLMMessage(role="user", content="Hi")])]

    async def test_gemini_provider_streams_tokens_and_maps_errors(self) -> None:
        sse = [
            'data: {"candidates":[{"content":{"parts":[{"text":"AuthZ "}]}}]}',
            'data: {"candidates":[{"content":{"parts":[{"text":"checks permissions."}]}}]}',
        ]
        async with httpx.AsyncClient(transport=MockSSETransport(lines=sse)) as client:
            provider = GeminiLLMProvider(api_key="test", model="gemini-2.5-flash", client=client)
            out = [t async for t in provider.stream_completion([LLMMessage(role="user", content="Hi")])]
            self.assertEqual("".join(out), "AuthZ checks permissions.")

        async with httpx.AsyncClient(transport=MockSSETransport(status_code=429)) as client:
            provider = GeminiLLMProvider(api_key="test", client=client)
            with self.assertRaises(LLMRateLimitError):
                _ = [t async for t in provider.stream_completion([LLMMessage(role="user", content="Hi")])]

    async def test_fallback_used_only_on_primary_failure_and_context_follow_up(self) -> None:
        cm = ContextManager()
        cm.add_question(
            session_id="s1",
            user_id="u1",
            turn=ContextTurn(
                question_id="q1",
                question_text="Explain OAuth2?",
                category="General Technical",
                topic="Security",
                intent="conceptual_explanation",
                is_follow_up=False,
                answer_summary="OAuth2 delegates authorization via tokens.",
            ),
        )

        primary_ok = FakeLLM(name="openai", model="gpt-4.1-mini", tokens=["Access ", "tokens."])
        fallback_unused = FakeLLM(name="gemini", model="gemini-2.5-flash", tokens=["Fallback"])

        class Reg:
            def __init__(self, p: LLMProvider, f: LLMProvider) -> None:
                self.p = p
                self.f = f

            def get_llm_provider(self, *, use_fallback: bool = False) -> LLMProvider:
                return self.f if use_fallback else self.p

        svc = AnswerGenerationService(registry=Reg(primary_ok, fallback_unused), context_manager=cm)  # type: ignore[arg-type]
        events = [
            e
            async for e in svc.stream_answer(
                session_id="s1",
                user_id="u1",
                question_id="q2",
                question_text="What about refresh tokens?",
                category="General Technical",
                topic="Security",
                intent="follow_up_clarification",
                target_role="Backend Engineer",
            )
        ]
        self.assertEqual(primary_ok.calls, 1)
        self.assertEqual(fallback_unused.calls, 0)
        self.assertEqual(events[-1]["type"], "answer.completed")
        self.assertFalse(events[-1]["fallback_used"])
        # Verify prior turn & prompt injection wrapper were included
        self.assertTrue(any("Explain OAuth2?" in m.content for m in primary_ok.last_messages))
        self.assertTrue(any("<untrusted_transcript>" in m.content for m in primary_ok.last_messages))

        # Now test fallback when primary fails
        primary_fail = FakeLLM(
            name="openai",
            model="gpt-4.1-mini",
            fail_with=LLMProviderError("Upstream 503"),
        )
        fallback_ok = FakeLLM(name="gemini", model="gemini-2.5-flash", tokens=["Recovered ", "answer."])
        svc_fb = AnswerGenerationService(registry=Reg(primary_fail, fallback_ok), context_manager=cm)  # type: ignore[arg-type]
        fb_events = [
            e
            async for e in svc_fb.stream_answer(
                session_id="s1",
                user_id="u1",
                question_id="q3",
                question_text="Design a rate limiter.",
                category="System Design",
                topic="Distributed Architecture",
                intent="architecture_design",
                target_role="Backend Engineer",
            )
        ]
        self.assertEqual(fallback_ok.calls, 1)
        self.assertEqual(fb_events[-1]["type"], "answer.completed")
        self.assertTrue(fb_events[-1]["fallback_used"])
        self.assertEqual(fb_events[-1]["provider"], "gemini")


class Phase4CategoryAndWSTests(unittest.TestCase):
    def test_category_formatting_rules(self) -> None:
        self.assertIn("Time Complexity", build_category_instruction("DSA", "concise"))
        self.assertIn("Key Trade-offs", build_category_instruction("System Design", "concise"))
        self.assertIn("STAR", build_category_instruction("Behavioural", "concise"))
        self.assertIn("Tech Choices", build_category_instruction("Project-related", "concise"))
        self.assertIn("Definition", build_category_instruction("Database", "concise"))

    def test_ws_streams_answer_and_supports_cancel_and_expand(self) -> None:
        secret = "test-super-secret-jwt-key-32-bytes!"
        settings = Settings(NEXT_PUBLIC_DEMO_MODE=False, SUPABASE_JWT_SECRET=secret)
        token = jwt.encode(
            {
                "sub": "user-1",
                "aud": "authenticated",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            },
            secret,
            algorithm="HS256",
        )

        class FakeRegistry:
            def __init__(self, _s: Settings) -> None:
                pass

            def get_stt_provider(self) -> STTProvider:
                return FakeSTT()

            def get_llm_provider(self, *, use_fallback: bool = False) -> LLMProvider:
                if use_fallback:
                    return FakeLLM(name="gemini", model="gemini-2.5-flash", tokens=["Fallback"])
                return FakeLLM(
                    name="openai",
                    model="gpt-4.1-mini",
                    tokens=["Authentication verifies who you are. ", "Authorization checks permissions."],
                )

        with (
            patch("app.api.sessions.get_settings", return_value=settings),
            patch("app.api.sessions.get_provider_registry", side_effect=lambda s: FakeRegistry(s)),
        ):
            app = create_app()
            app.dependency_overrides[get_settings] = lambda: settings
            client = TestClient(app)

            created = client.post(
                "/api/v1/copilot/sessions",
                headers={"Authorization": f"Bearer {token}"},
                json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": True},
            )
            sid = created.json()["data"]["session_id"]

            with client.websocket_connect(f"/ws/copilot/{sid}?token={token}") as ws:
                conn = ws.receive_json()
                self.assertEqual(conn["type"], "status.connection")

                ws.send_bytes(make_pcm_frame())

                seen_types: list[str] = []
                question_id = ""
                for _ in range(15):
                    evt = ws.receive_json()
                    seen_types.append(evt["type"])
                    if evt["type"] == "question.detected":
                        question_id = evt["question_id"]
                    if evt["type"] == "status.processing" and evt["stage"] == "ready":
                        if "answer.completed" in seen_types:
                            break

                self.assertIn("question.detected", seen_types)
                self.assertIn("answer.started", seen_types)
                self.assertIn("answer.delta", seen_types)
                self.assertIn("answer.completed", seen_types)

                # Request expanded answer
                ws.send_json({"type": "answer.expand", "question_id": question_id})
                exp_types: list[str] = []
                for _ in range(10):
                    evt = ws.receive_json()
                    exp_types.append(evt["type"])
                    if evt["type"] == "answer.completed":
                        break
                self.assertIn("answer.started", exp_types)
                self.assertIn("answer.completed", exp_types)

                ws.send_json({"type": "control.stop"})


if __name__ == "__main__":
    unittest.main()
