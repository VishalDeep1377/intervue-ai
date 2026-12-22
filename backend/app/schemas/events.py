"""Validated event schemas for real-time transcription, question intelligence, and streaming answers."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class QuestionDetectedEvent(BaseModel):
    """Structured event emitted when a complete interview question is detected and classified."""

    type: Literal["question.detected"] = "question.detected"
    session_id: str
    question_id: str
    question_text: str = Field(min_length=1)
    category: str
    topic: str
    intent: str
    confidence: float = Field(ge=0.0, le=1.0)
    timestamp: datetime
    is_follow_up: bool = False
    is_ambiguous: bool = False
    speaker: str | None = None
    transcription_latency_ms: float | None = None
    classification_latency_ms: float = Field(ge=0.0)


class ContextUpdatedEvent(BaseModel):
    """Structured event emitted after session context is updated."""

    type: Literal["context.updated"] = "context.updated"
    session_id: str
    context_size: int = Field(ge=0)
    last_question_id: str | None = None


class ProcessingStatusEvent(BaseModel):
    """Structured event indicating current pipeline processing stage."""

    type: Literal["status.processing"] = "status.processing"
    session_id: str
    stage: Literal["listening", "transcribing", "classifying", "generating", "ready"]


class AnswerStartedEvent(BaseModel):
    """Emitted when LLM answer generation begins for a question."""

    type: Literal["answer.started"] = "answer.started"
    session_id: str
    question_id: str
    mode: Literal["concise", "expanded"] = "concise"
    provider: str
    model: str


class AnswerDeltaEvent(BaseModel):
    """Emitted for each incremental token chunk streamed from the LLM."""

    type: Literal["answer.delta"] = "answer.delta"
    session_id: str
    question_id: str
    delta: str


class AnswerCompletedEvent(BaseModel):
    """Emitted when streaming answer generation completes."""

    type: Literal["answer.completed"] = "answer.completed"
    session_id: str
    question_id: str
    answer_text: str
    provider: str
    model: str
    fallback_used: bool = False
    ttft_ms: float = Field(ge=0.0)
    total_ms: float = Field(ge=0.0)
    tokens_per_sec: float | None = None


class AnswerErrorEvent(BaseModel):
    """Emitted when both primary and fallback providers fail."""

    type: Literal["answer.error"] = "answer.error"
    session_id: str
    question_id: str
    code: str
    message: str


class AnswerCancelledEvent(BaseModel):
    """Emitted when an active answer generation is cancelled by user or disconnect."""

    type: Literal["answer.cancelled"] = "answer.cancelled"
    session_id: str
    question_id: str
    partial_text: str = ""
