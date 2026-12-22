"""Streaming transcription orchestration, question intelligence, and latency metrics."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
import time
from typing import cast
from uuid import uuid4

from app.providers.base import STTProvider
from app.schemas.events import ContextUpdatedEvent, ProcessingStatusEvent, QuestionDetectedEvent
from app.services.audio_service import AudioService
from app.services.context_manager import ContextManager, ContextTurn
from app.services.question_classifier import QuestionCategory, QuestionClassifier

_QUESTION_PREFIXES = (
    "what ",
    "why ",
    "how ",
    "when ",
    "where ",
    "who ",
    "which ",
    "explain ",
    "describe ",
    "tell me ",
    "can you ",
    "could you ",
    "would you ",
    "walk me through ",
    "compare ",
    "design ",
    "implement ",
    "write ",
    "and ",
    "what about ",
    "how about ",
)


def is_complete_question(text: str) -> bool:
    """Heuristic check for a complete, non-trivial question or interview prompt."""
    cleaned = " ".join(text.strip().split())
    if len(cleaned) < 10 or len(cleaned.split()) < 3:
        return False
    lower = cleaned.lower()
    if cleaned.endswith("?"):
        return True
    return lower.startswith(_QUESTION_PREFIXES)


def _normalize_question(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    return cleaned.rstrip("?.!")


@dataclass(slots=True)
class TranscriptionMetrics:
    """Non-sensitive latency and throughput counters for STT and Question Classification."""

    interim_events: int = 0
    final_events: int = 0
    questions_detected: int = 0
    last_interim_latency_ms: float | None = None
    last_final_latency_ms: float | None = None
    last_classification_latency_ms: float | None = None
    _interim_samples_ms: list[float] = field(default_factory=list)
    _classification_samples_ms: list[float] = field(default_factory=list)

    def record_interim(self, latency_ms: float | None) -> None:
        self.interim_events += 1
        if latency_ms is not None:
            self.last_interim_latency_ms = round(latency_ms, 1)
            self._interim_samples_ms.append(latency_ms)

    def record_final(self, latency_ms: float | None) -> None:
        self.final_events += 1
        if latency_ms is not None:
            self.last_final_latency_ms = round(latency_ms, 1)

    def record_classification(self, latency_ms: float) -> None:
        self.last_classification_latency_ms = round(latency_ms, 3)
        self._classification_samples_ms.append(latency_ms)

    def snapshot(self) -> dict[str, object]:
        avg_interim = (
            round(sum(self._interim_samples_ms) / len(self._interim_samples_ms), 1)
            if self._interim_samples_ms
            else None
        )
        avg_cls = (
            round(sum(self._classification_samples_ms) / len(self._classification_samples_ms), 3)
            if self._classification_samples_ms
            else None
        )
        return {
            "interim_events": self.interim_events,
            "final_events": self.final_events,
            "questions_detected": self.questions_detected,
            "last_interim_latency_ms": self.last_interim_latency_ms,
            "last_final_latency_ms": self.last_final_latency_ms,
            "avg_interim_latency_ms": avg_interim,
            "last_classification_latency_ms": self.last_classification_latency_ms,
            "avg_classification_latency_ms": avg_cls,
        }


class TranscriptionService:
    """Bridges AudioService + STTProvider -> QuestionClassifier -> ContextManager."""

    def __init__(
        self,
        *,
        session_id: str,
        user_id: str,
        provider: STTProvider,
        audio_service: AudioService,
        classifier: QuestionClassifier | None = None,
        context_manager: ContextManager | None = None,
    ) -> None:
        self.session_id = session_id
        self.user_id = user_id
        self._provider = provider
        self._audio = audio_service
        self._classifier = classifier or QuestionClassifier()
        self._context = context_manager or ContextManager()
        self.metrics = TranscriptionMetrics()
        self._utterance_parts: list[str] = []
        self._last_speaker: str | None = None
        self._seen_questions: set[str] = set()

    async def start(self, *, keyterms: list[str] | None = None) -> None:
        await self._provider.connect(sample_rate=self._audio.sample_rate, keyterms=keyterms)

    async def push_audio(self, pcm_chunk: bytes) -> None:
        validated, _ = self._audio.process_chunk(pcm_chunk)
        await self._provider.send_audio(validated)

    async def iter_structured_events(self) -> AsyncIterator[dict[str, object]]:
        """Yield validated JSON-serializable events for the WebSocket client."""
        async for event in self._provider.receive_events():
            now = time.monotonic()
            speech_ts = self._audio.metrics.first_speech_ts
            stt_latency_ms = (now - speech_ts) * 1000.0 if speech_ts is not None else None

            if not event.is_final:
                if event.text:
                    self.metrics.record_interim(stt_latency_ms)
                    yield {
                        "type": "transcript.interim",
                        "session_id": self.session_id,
                        "text": event.text,
                        "speaker": event.speaker,
                        "latency_ms": self.metrics.last_interim_latency_ms,
                    }
                continue

            if event.text:
                self.metrics.record_final(stt_latency_ms)
                self._utterance_parts.append(event.text)
                if event.speaker:
                    self._last_speaker = event.speaker

                yield {
                    "type": "transcript.final",
                    "session_id": self.session_id,
                    "text": event.text,
                    "speaker": event.speaker,
                    "confidence": event.confidence,
                    "latency_ms": self.metrics.last_final_latency_ms,
                }

            should_flush = event.speech_final or (
                bool(event.text) and event.text.rstrip().endswith("?")
            )
            if should_flush and self._utterance_parts:
                candidate = " ".join(self._utterance_parts).strip()
                self._utterance_parts.clear()
                self._audio.reset_speech_timer()

                if is_complete_question(candidate):
                    norm = _normalize_question(candidate)
                    if norm in self._seen_questions:
                        continue
                    if len(self._seen_questions) >= 200:
                        self._seen_questions.clear()
                    self._seen_questions.add(norm)

                    yield ProcessingStatusEvent(
                        session_id=self.session_id,
                        stage="classifying",
                    ).model_dump(mode="json")

                    last_turn = self._context.get_last_turn(self.session_id, self.user_id)
                    cls_start = time.perf_counter()
                    classified = self._classifier.classify(
                        candidate,
                        has_prior_context=last_turn is not None,
                        last_category=cast(QuestionCategory, last_turn.category)
                        if last_turn is not None
                        else None,
                        last_topic=last_turn.topic if last_turn is not None else None,
                    )
                    cls_ms = (time.perf_counter() - cls_start) * 1000.0
                    self.metrics.record_classification(cls_ms)
                    self.metrics.questions_detected += 1

                    question_id = f"q_{uuid4().hex[:12]}"
                    detected_event = QuestionDetectedEvent(
                        session_id=self.session_id,
                        question_id=question_id,
                        question_text=classified.sanitized_text,
                        category=classified.category,
                        topic=classified.topic,
                        intent=classified.intent,
                        confidence=classified.confidence,
                        timestamp=datetime.now(timezone.utc),
                        is_follow_up=classified.is_follow_up,
                        is_ambiguous=classified.is_ambiguous,
                        speaker=self._last_speaker,
                        transcription_latency_ms=self.metrics.last_final_latency_ms,
                        classification_latency_ms=round(cls_ms, 3),
                    )
                    yield detected_event.model_dump(mode="json")

                    turns = self._context.add_question(
                        session_id=self.session_id,
                        user_id=self.user_id,
                        turn=ContextTurn(
                            question_id=question_id,
                            question_text=classified.sanitized_text,
                            category=classified.category,
                            topic=classified.topic,
                            intent=classified.intent,
                            is_follow_up=classified.is_follow_up,
                        ),
                    )
                    yield ContextUpdatedEvent(
                        session_id=self.session_id,
                        context_size=len(turns),
                        last_question_id=question_id,
                    ).model_dump(mode="json")

                    yield ProcessingStatusEvent(
                        session_id=self.session_id,
                        stage="ready",
                    ).model_dump(mode="json")

    async def stop(self) -> None:
        await self._provider.close()
