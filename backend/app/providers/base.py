"""Abstract interfaces for swappable STT and LLM providers."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal


@dataclass(slots=True)
class TranscriptEvent:
    """Normalized streaming transcript event emitted by any STT provider."""

    text: str
    is_final: bool
    speech_final: bool = False
    speaker: str | None = None
    confidence: float | None = None


@dataclass(slots=True)
class LLMMessage:
    """Normalized chat message passed to any LLM provider."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(slots=True)
class LLMStreamConfig:
    """Normalized generation parameters across LLM providers."""

    temperature: float = 0.2
    max_tokens: int = 350
    timeout_seconds: float = 15.0
    extra: dict[str, object] = field(default_factory=dict)


class STTProvider(ABC):
    """Provider-agnostic interface for real-time streaming Speech-to-Text."""

    name: str

    @abstractmethod
    async def connect(self, *, sample_rate: int = 16000, keyterms: list[str] | None = None) -> None:
        """Open a streaming transcription session."""

    @abstractmethod
    async def send_audio(self, pcm_chunk: bytes) -> None:
        """Send raw 16-bit PCM audio bytes to the provider."""

    @abstractmethod
    def receive_events(self) -> AsyncIterator[TranscriptEvent]:
        """Yield normalized TranscriptEvent items as audio is processed."""

    @abstractmethod
    async def close(self) -> None:
        """Close the streaming session cleanly."""


class LLMProvider(ABC):
    """Provider-agnostic interface for streaming LLM answer generation."""

    name: str
    model: str

    @abstractmethod
    def stream_completion(
        self,
        messages: list[LLMMessage],
        config: LLMStreamConfig | None = None,
    ) -> AsyncIterator[str]:
        """Yield incremental text tokens from the model."""

    @abstractmethod
    async def healthcheck(self) -> bool:
        """Return True if the provider is configured and reachable."""
