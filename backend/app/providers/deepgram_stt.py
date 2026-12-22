"""Deepgram Nova-3 real-time streaming Speech-to-Text provider."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import json
import logging
from typing import Any
from urllib.parse import urlencode

import websockets
from websockets.exceptions import ConnectionClosed

from app.providers.base import STTProvider, TranscriptEvent

logger = logging.getLogger(__name__)

DEFAULT_TECH_KEYTERMS: tuple[str, ...] = (
    "authentication",
    "authorization",
    "OAuth",
    "JWT",
    "WebSocket",
    "FastAPI",
    "Next.js",
    "TypeScript",
    "PostgreSQL",
    "Supabase",
    "Redis",
    "Kubernetes",
    "Docker",
    "microservices",
    "load balancer",
    "ACID",
    "CAP theorem",
    "Big-O",
    "hash map",
    "binary search",
    "transformer",
    "RAG",
    "LLM",
)


class DeepgramSTTError(RuntimeError):
    """Raised when Deepgram WebSocket connection or streaming fails."""


class DeepgramSTTProvider(STTProvider):
    """Streaming STT adapter for Deepgram's WebSocket `/v1/listen` API."""

    name = "deepgram"

    def __init__(self, *, api_key: str, model: str = "nova-3") -> None:
        self._api_key = api_key
        self._model = model
        self._ws: Any = None
        self._keepalive_task: asyncio.Task[None] | None = None
        self._last_audio_ts: float = 0.0
        self._closed = False

    def _build_url(self, *, sample_rate: int, keyterms: list[str] | None) -> str:
        params: list[tuple[str, str]] = [
            ("model", self._model),
            ("language", "en"),
            ("encoding", "linear16"),
            ("sample_rate", str(sample_rate)),
            ("channels", "1"),
            ("interim_results", "true"),
            ("smart_format", "true"),
            ("punctuate", "true"),
            ("diarize", "true"),
            ("endpointing", "300"),
            ("utterance_end_ms", "1000"),
            ("vad_events", "true"),
        ]
        terms = keyterms if keyterms is not None else list(DEFAULT_TECH_KEYTERMS)
        for term in terms[:50]:
            cleaned = term.strip()
            if cleaned:
                params.append(("keyterm", cleaned))
        return f"wss://api.deepgram.com/v1/listen?{urlencode(params)}"

    async def connect(self, *, sample_rate: int = 16000, keyterms: list[str] | None = None) -> None:
        if not self._api_key:
            raise DeepgramSTTError("DEEPGRAM_API_KEY is not configured.")
        url = self._build_url(sample_rate=sample_rate, keyterms=keyterms)
        self._closed = False
        try:
            self._ws = await websockets.connect(
                url,
                additional_headers={"Authorization": f"Token {self._api_key}"},
                ping_interval=20,
                ping_timeout=10,
                max_size=2**20,
            )
        except Exception as exc:
            raise DeepgramSTTError(f"Failed to connect to Deepgram STT: {exc}") from exc

        self._last_audio_ts = asyncio.get_running_loop().time()
        self._keepalive_task = asyncio.create_task(self._keepalive_loop())

    async def _keepalive_loop(self) -> None:
        try:
            while not self._closed and self._ws is not None:
                await asyncio.sleep(5.0)
                now = asyncio.get_running_loop().time()
                if now - self._last_audio_ts >= 5.0:
                    await self._ws.send(json.dumps({"type": "KeepAlive"}))
        except (ConnectionClosed, asyncio.CancelledError):
            return
        except Exception:
            logger.debug("Deepgram keepalive stopped", exc_info=True)

    async def send_audio(self, pcm_chunk: bytes) -> None:
        if self._ws is None or self._closed:
            raise DeepgramSTTError("Deepgram WebSocket is not connected.")
        self._last_audio_ts = asyncio.get_running_loop().time()
        await self._ws.send(pcm_chunk)

    async def receive_events(self) -> AsyncIterator[TranscriptEvent]:
        if self._ws is None:
            return
        try:
            async for raw_message in self._ws:
                if isinstance(raw_message, bytes):
                    continue
                payload = json.loads(raw_message)
                msg_type = payload.get("type")

                if msg_type == "UtteranceEnd":
                    yield TranscriptEvent(text="", is_final=True, speech_final=True)
                    continue

                if msg_type != "Results":
                    continue

                channel = payload.get("channel") or {}
                alternatives = channel.get("alternatives") or []
                if not alternatives:
                    continue

                alt = alternatives[0]
                transcript = (alt.get("transcript") or "").strip()
                is_final = bool(payload.get("is_final", False))
                speech_final = bool(payload.get("speech_final", False))
                confidence = alt.get("confidence")

                speaker_label: str | None = None
                words = alt.get("words") or []
                if words and isinstance(words[0], dict) and words[0].get("speaker") is not None:
                    speaker_label = f"speaker_{words[0]['speaker']}"

                if transcript or speech_final:
                    yield TranscriptEvent(
                        text=transcript,
                        is_final=is_final,
                        speech_final=speech_final,
                        speaker=speaker_label,
                        confidence=float(confidence) if isinstance(confidence, (int, float)) else None,
                    )
        except ConnectionClosed:
            return

    async def close(self) -> None:
        self._closed = True
        if self._keepalive_task is not None:
            self._keepalive_task.cancel()
            try:
                await self._keepalive_task
            except asyncio.CancelledError:
                pass
            self._keepalive_task = None

        if self._ws is not None:
            try:
                await self._ws.send(json.dumps({"type": "CloseStream"}))
            except Exception:
                pass
            try:
                await self._ws.close()
            except Exception:
                pass
            self._ws = None
