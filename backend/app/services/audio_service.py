"""Audio validation, lightweight energy VAD, and non-sensitive stream metrics."""

from __future__ import annotations

from array import array
from dataclasses import dataclass
import math
import time

MAX_PCM_CHUNK_BYTES = 65536
SILENCE_RMS_THRESHOLD = 180.0


class AudioValidationError(ValueError):
    """Raised when an incoming audio frame violates expected 16kHz linear16 PCM format."""


@dataclass(slots=True)
class AudioMetrics:
    """Non-sensitive counters and timing for an active audio stream."""

    frames_received: int = 0
    bytes_received: int = 0
    speech_frames: int = 0
    silence_frames: int = 0
    last_rms: float = 0.0
    first_speech_ts: float | None = None
    last_frame_ts: float | None = None


class AudioService:
    """Validates 16 kHz mono linear16 PCM chunks without storing raw audio."""

    def __init__(self, *, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self.metrics = AudioMetrics()

    def process_chunk(self, chunk: bytes) -> tuple[bytes, bool]:
        """Validate a PCM frame and return (chunk, is_speech) without persisting audio."""
        if not chunk:
            raise AudioValidationError("Empty audio frame received.")
        if len(chunk) > MAX_PCM_CHUNK_BYTES:
            raise AudioValidationError(
                f"Audio frame exceeds maximum size ({MAX_PCM_CHUNK_BYTES} bytes)."
            )
        if len(chunk) % 2 != 0:
            raise AudioValidationError("linear16 PCM frame byte length must be even.")

        samples = array("h")
        samples.frombytes(chunk)
        sum_sq = sum(s * s for s in samples)
        rms = math.sqrt(sum_sq / len(samples)) if samples else 0.0

        now = time.monotonic()
        is_speech = rms >= SILENCE_RMS_THRESHOLD

        self.metrics.frames_received += 1
        self.metrics.bytes_received += len(chunk)
        self.metrics.last_rms = round(rms, 2)
        self.metrics.last_frame_ts = now

        if is_speech:
            self.metrics.speech_frames += 1
            if self.metrics.first_speech_ts is None:
                self.metrics.first_speech_ts = now
        else:
            self.metrics.silence_frames += 1

        return chunk, is_speech

    def reset_speech_timer(self) -> None:
        """Reset utterance speech start timer after a finalized turn."""
        self.metrics.first_speech_ts = None

    def snapshot_metrics(self) -> dict[str, object]:
        """Return non-sensitive audio pipeline metrics."""
        return {
            "sample_rate": self.sample_rate,
            "frames_received": self.metrics.frames_received,
            "bytes_received": self.metrics.bytes_received,
            "speech_frames": self.metrics.speech_frames,
            "silence_frames": self.metrics.silence_frames,
            "last_rms": self.metrics.last_rms,
        }
