"""Phase 2 unit and WebSocket integration tests for INTERVUE AI FastAPI backend."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import jwt

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings
from app.main import create_app
from app.providers.base import STTProvider, TranscriptEvent
from app.providers.deepgram_stt import DeepgramSTTProvider
from app.services.audio_service import AudioService, AudioValidationError
from app.services.transcription_service import TranscriptionService, is_complete_question


def make_pcm_frame(amplitude: int = 1200, samples: int = 1600) -> bytes:
    """Create a 100ms 16kHz mono linear16 PCM frame."""
    return struct.pack("<" + "h" * samples, *([amplitude] * samples))


class MockStreamingSTT(STTProvider):
    """In-memory deterministic STT provider for testing the full WS pipeline."""

    name = "mock-stt"

    def __init__(self) -> None:
        self.connected = False
        self.closed = False
        self.received_chunks: list[bytes] = []
        self._queue: asyncio.Queue[TranscriptEvent | None] = asyncio.Queue()

    async def connect(self, *, sample_rate: int = 16000, keyterms: list[str] | None = None) -> None:
        self.connected = True

    async def send_audio(self, pcm_chunk: bytes) -> None:
        self.received_chunks.append(pcm_chunk)
        if len(self.received_chunks) == 1:
            await self._queue.put(
                TranscriptEvent(
                    text="Explain the difference between",
                    is_final=False,
                    speaker="speaker_0",
                )
            )
        elif len(self.received_chunks) == 2:
            await self._queue.put(
                TranscriptEvent(
                    text="Explain the difference between authentication and authorization?",
                    is_final=True,
                    speech_final=True,
                    speaker="speaker_0",
                    confidence=0.98,
                )
            )
            # Duplicate should be deduplicated by TranscriptionService
            await self._queue.put(
                TranscriptEvent(
                    text="Explain the difference between authentication and authorization?",
                    is_final=True,
                    speech_final=True,
                    speaker="speaker_0",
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
        self.closed = True
        await self._queue.put(None)


class Phase2BackendTests(unittest.TestCase):
    def test_audio_service_validates_pcm_and_detects_speech(self) -> None:
        svc = AudioService(sample_rate=16000)
        chunk, is_speech = svc.process_chunk(make_pcm_frame(amplitude=1500))
        self.assertEqual(len(chunk), 3200)
        self.assertTrue(is_speech)
        self.assertEqual(svc.metrics.speech_frames, 1)

        with self.assertRaises(AudioValidationError):
            svc.process_chunk(b"")
        with self.assertRaises(AudioValidationError):
            svc.process_chunk(b"\x00\x01\x02")  # odd byte length

    def test_question_boundary_heuristics(self) -> None:
        self.assertFalse(is_complete_question("hello"))
        self.assertFalse(is_complete_question("um okay"))
        self.assertTrue(is_complete_question("Explain the difference between TCP and UDP."))
        self.assertTrue(is_complete_question("How does a hash map handle collisions?"))

    def test_deepgram_url_includes_nova3_and_keyterms(self) -> None:
        provider = DeepgramSTTProvider(api_key="test-key", model="nova-3")
        url = provider._build_url(sample_rate=16000, keyterms=["Kubernetes", "OAuth"])
        self.assertIn("model=nova-3", url)
        self.assertIn("encoding=linear16", url)
        self.assertIn("interim_results=true", url)
        self.assertIn("keyterm=Kubernetes", url)
        self.assertIn("keyterm=OAuth", url)

    def test_consent_and_jwt_enforced_and_ws_streams_events(self) -> None:
        secret = "test-super-secret-jwt-key-32-bytes!"
        settings = Settings(
            NEXT_PUBLIC_DEMO_MODE=False,
            SUPABASE_JWT_SECRET=secret,
            DEEPGRAM_API_KEY="test-key",
        )
        exp = datetime.now(timezone.utc) + timedelta(minutes=5)
        token = jwt.encode(
            {"sub": "user-123", "email": "cand@test.local", "aud": "authenticated", "exp": exp},
            secret,
            algorithm="HS256",
        )
        other_token = jwt.encode(
            {"sub": "user-999", "aud": "authenticated", "exp": exp},
            secret,
            algorithm="HS256",
        )

        mock_stt = MockStreamingSTT()

        from app.providers.registry import ProviderNotReadyError

        class FakeRegistry:
            def __init__(self, _settings: Settings) -> None:
                pass

            def get_stt_provider(self) -> STTProvider:
                return mock_stt

            def get_llm_provider(self, *, use_fallback: bool = False):  # type: ignore[no-untyped-def]
                raise ProviderNotReadyError("Not configured in Phase 2 test")

        with (
            patch("app.api.sessions.get_settings", return_value=settings),
            patch("app.api.sessions.get_provider_registry", side_effect=lambda s: FakeRegistry(s)),
        ):
            app = create_app()
            app.dependency_overrides[get_settings] = lambda: settings
            client = TestClient(app)

            # Unauthenticated rejected
            unauth = client.post(
                "/api/v1/copilot/sessions",
                json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": True},
            )
            self.assertEqual(unauth.status_code, 401)

            # Missing consent rejected
            no_consent = client.post(
                "/api/v1/copilot/sessions",
                headers={"Authorization": f"Bearer {token}"},
                json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": False},
            )
            self.assertEqual(no_consent.status_code, 422)

            # Create consented session
            created = client.post(
                "/api/v1/copilot/sessions",
                headers={"Authorization": f"Bearer {token}"},
                json={"target_role": "SDE", "audio_source": "microphone", "consent_acknowledged": True},
            )
            self.assertEqual(created.status_code, 201)
            session_id = created.json()["data"]["session_id"]

            # Cross-user WebSocket access rejected
            with self.assertRaises(Exception):
                with client.websocket_connect(f"/ws/copilot/{session_id}?token={other_token}"):
                    pass

            # Owner connects, streams 2 PCM frames, receives interim + final + deduplicated question
            with client.websocket_connect(f"/ws/copilot/{session_id}?token={token}") as ws:
                conn_evt = ws.receive_json()
                self.assertEqual(conn_evt["type"], "status.connection")
                self.assertEqual(conn_evt["state"], "connected")

                ws.send_bytes(make_pcm_frame())
                interim_evt = ws.receive_json()
                self.assertEqual(interim_evt["type"], "transcript.interim")
                self.assertIn("difference between", interim_evt["text"])

                ws.send_bytes(make_pcm_frame())
                final_evt = ws.receive_json()
                self.assertEqual(final_evt["type"], "transcript.final")

                proc_evt = ws.receive_json()
                self.assertEqual(proc_evt["type"], "status.processing")
                self.assertEqual(proc_evt["stage"], "classifying")

                q_evt = ws.receive_json()
                self.assertEqual(q_evt["type"], "question.detected")
                self.assertIn("authentication and authorization", q_evt["question_text"])
                self.assertEqual(q_evt["category"], "General Technical")

                ctx_evt = ws.receive_json()
                self.assertEqual(ctx_evt["type"], "context.updated")
                self.assertEqual(ctx_evt["context_size"], 1)

                ready_evt = ws.receive_json()
                self.assertEqual(ready_evt["type"], "status.processing")
                self.assertIn(ready_evt["stage"], ("ready", "generating"))

                # Duplicate final does not emit a second question.detected
                dup_final = None
                for _ in range(5):
                    evt = ws.receive_json()
                    if evt.get("type") == "transcript.final":
                        dup_final = evt
                        break
                self.assertIsNotNone(dup_final)

                ws.send_json({"type": "control.stop"})
                stopped_evt = None
                for _ in range(10):
                    evt = ws.receive_json()
                    if evt.get("type") == "status.connection" and evt.get("state") == "stopped":
                        stopped_evt = evt
                        break
                self.assertIsNotNone(stopped_evt)
                assert stopped_evt is not None
                self.assertEqual(stopped_evt["metrics"]["transcription"]["questions_detected"], 1)

            self.assertTrue(mock_stt.closed)

            # Delete session cleanly
            deleted = client.delete(
                f"/api/v1/copilot/sessions/{session_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(deleted.status_code, 204)


if __name__ == "__main__":
    unittest.main()
