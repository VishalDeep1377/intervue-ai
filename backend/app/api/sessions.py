"""Copilot session REST endpoints, WS ticket auth, rate limiting, and real-time WebSocket."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
from typing import cast
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field

from app.config import Settings, get_settings
from app.providers.deepgram_stt import DeepgramSTTError
from app.providers.registry import ProviderNotReadyError, ProviderRegistry
from app.schemas.events import ContextUpdatedEvent, ProcessingStatusEvent, QuestionDetectedEvent
from app.services.answer_generator import AnswerGenerationService, AnswerMode
from app.services.audio_service import AudioService, AudioValidationError
from app.services.auth import verify_bearer_token
from app.services.context_manager import ContextManager, ContextTurn
from app.services.question_classifier import QuestionCategory, QuestionClassifier
from app.services.redis_store import (
    RateLimiter,
    RedisContextStore,
    RedisUnavailableError,
    WSTicketStore,
    build_redis_client,
    check_redis_health,
)
from app.services.session_manager import AudioSource, SessionManager
from app.services.transcription_service import TranscriptionService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/copilot", tags=["copilot"])
ws_router = APIRouter(tags=["copilot-ws"])

_init_settings = get_settings()
_redis_client = build_redis_client(_init_settings.redis_url)
_session_manager = SessionManager(
    redis_client=_redis_client,
    ttl_seconds=_init_settings.session_ttl_seconds,
    fail_closed=(_init_settings.environment == "production"),
)
_context_manager = ContextManager(
    store=(
        RedisContextStore(_redis_client, ttl_seconds=_init_settings.context_ttl_seconds)
        if _redis_client is not None
        else None
    )
)
_ws_ticket_store = WSTicketStore(
    client=_redis_client,
    ttl_seconds=_init_settings.ws_ticket_ttl_seconds,
    fail_closed=(_init_settings.environment == "production"),
)
_rate_limiter = RateLimiter(
    client=_redis_client,
    fail_closed=(_init_settings.environment == "production"),
)
_question_classifier = QuestionClassifier()

_observability_counters: dict[str, int] = {
    "concurrent_ws": 0,
    "ws_failures": 0,
    "rate_limit_hits": 0,
    "provider_failures": 0,
    "expired_sessions_rejected": 0,
}


class CreateSessionRequest(BaseModel):
    target_role: str = Field(min_length=2, max_length=120)
    audio_source: AudioSource
    consent_acknowledged: bool
    retain_transcript: bool = False


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    prefix = "bearer "
    if authorization.lower().startswith(prefix):
        return authorization[len(prefix) :].strip()
    return None


def _client_ip(request: Request, settings: Settings) -> str:
    peer = request.client.host if request.client else "unknown"
    trusted = settings.trusted_proxy_list
    if trusted and (peer in trusted or "*" in trusted):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return peer


def _enforce_rate_limit(*, scope: str, key: str, limit: int) -> None:
    try:
        allowed = _rate_limiter.allow(scope=scope, key=key, limit=limit, window_seconds=60)
    except RedisUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "RATE_LIMITER_UNAVAILABLE", "message": str(exc)},
        ) from exc
    if not allowed:
        _observability_counters["rate_limit_hits"] += 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "RATE_LIMIT_EXCEEDED",
                "message": "Too many requests. Please wait a moment before retrying.",
            },
        )


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def create_copilot_session(
    body: CreateSessionRequest,
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Create a consented copilot session and issue a single-use WebSocket ticket."""
    user = verify_bearer_token(_extract_bearer(authorization), settings)
    _enforce_rate_limit(
        scope="session_create_user",
        key=user.user_id,
        limit=settings.rate_limit_session_create_per_min,
    )
    _enforce_rate_limit(
        scope="session_create_ip",
        key=_client_ip(request, settings),
        limit=settings.rate_limit_session_create_per_min * 2,
    )

    try:
        session = _session_manager.create_session(
            user_id=user.user_id,
            target_role=body.target_role,
            audio_source=body.audio_source,
            consent_acknowledged=body.consent_acknowledged,
            retain_transcript=body.retain_transcript,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "CONSENT_REQUIRED", "message": str(exc)},
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "SESSION_ALREADY_ACTIVE", "message": str(exc)},
        ) from exc

    ws_ticket = _ws_ticket_store.issue(session_id=session.session_id, user_id=user.user_id)
    return {
        "data": {
            "session_id": session.session_id,
            "status": session.status,
            "audio_source": session.audio_source,
            "retain_transcript": session.retain_transcript,
            "ws_path": f"/ws/copilot/{session.session_id}",
            "ws_ticket": ws_ticket,
        }
    }


@router.post("/sessions/{session_id}/ws-ticket")
async def issue_ws_ticket(
    session_id: str,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Issue a fresh single-use WebSocket ticket for reconnections without exposing JWTs in URLs."""
    user = verify_bearer_token(_extract_bearer(authorization), settings)
    _enforce_rate_limit(
        scope="ws_ticket",
        key=user.user_id,
        limit=settings.rate_limit_ws_connect_per_min,
    )
    session = _session_manager.get_owned_session(session_id, user.user_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SESSION_NOT_FOUND", "message": "Copilot session not found."},
        )
    ticket = _ws_ticket_store.issue(session_id=session.session_id, user_id=user.user_id)
    return {"data": {"ws_ticket": ticket}}


@router.post("/sessions/{session_id}/stop")
async def stop_copilot_session(
    session_id: str,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Stop an owned copilot session and return non-sensitive metrics."""
    user = verify_bearer_token(_extract_bearer(authorization), settings)
    session = _session_manager.stop_session(session_id, user.user_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SESSION_NOT_FOUND", "message": "Copilot session not found."},
        )
    return {
        "data": {
            "session_id": session.session_id,
            "status": session.status,
            "metrics": session.last_metrics,
        }
    }


@router.post("/sessions/{session_id}/context/reset")
async def reset_copilot_context(
    session_id: str,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Reset conversation context for an owned session."""
    user = verify_bearer_token(_extract_bearer(authorization), settings)
    session = _session_manager.get_owned_session(session_id, user.user_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SESSION_NOT_FOUND", "message": "Copilot session not found."},
        )
    _context_manager.reset_context(session_id, user.user_id)
    return {"data": {"session_id": session_id, "context_size": 0}}


@router.get("/sessions/{session_id}/metrics")
async def get_copilot_metrics(
    session_id: str,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Return non-sensitive audio, transcription & answer latency metrics."""
    user = verify_bearer_token(_extract_bearer(authorization), settings)
    session = _session_manager.get_owned_session(session_id, user.user_id)
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SESSION_NOT_FOUND", "message": "Copilot session not found."},
        )
    return {"data": {"session_id": session.session_id, "status": session.status, "metrics": session.last_metrics}}


@router.get("/observability")
async def get_observability_snapshot(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """Return non-sensitive operational counters (no raw audio, transcripts, or secrets)."""
    verify_bearer_token(_extract_bearer(authorization), settings)
    return {
        "data": {
            "active_sessions": _session_manager.active_session_count(),
            "redis": check_redis_health(_redis_client),
            **_observability_counters,
        }
    }


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_copilot_session(
    session_id: str,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """Immediately delete an owned copilot session and its isolated context."""
    user = verify_bearer_token(_extract_bearer(authorization), settings)
    deleted = _session_manager.delete_session(session_id, user.user_id)
    _context_manager.delete_context(session_id, user.user_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "SESSION_NOT_FOUND", "message": "Copilot session not found."},
        )


def get_session_manager() -> SessionManager:
    return _session_manager


def get_context_manager() -> ContextManager:
    return _context_manager


def get_ws_ticket_store() -> WSTicketStore:
    return _ws_ticket_store


def get_rate_limiter() -> RateLimiter:
    return _rate_limiter


def get_provider_registry(settings: Settings) -> ProviderRegistry:
    return ProviderRegistry(settings)


@ws_router.websocket("/ws/copilot/{session_id}")
async def copilot_websocket(
    websocket: WebSocket,
    session_id: str,
    ticket: str | None = Query(default=None),
    token: str | None = Query(default=None),
) -> None:
    """Authenticated real-time audio -> STT -> question intelligence -> streaming LLM WebSocket."""
    settings = get_settings()

    # Prefer single-use WS ticket; fall back to JWT token only if provided
    user_id: str | None = None
    if ticket:
        user_id = _ws_ticket_store.consume(ticket=ticket, session_id=session_id)
        if user_id is None:
            _observability_counters["ws_failures"] += 1
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
    else:
        try:
            user = verify_bearer_token(token, settings)
            user_id = user.user_id
        except HTTPException:
            _observability_counters["ws_failures"] += 1
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

    if not _rate_limiter.allow(
        scope="ws_connect",
        key=user_id,
        limit=settings.rate_limit_ws_connect_per_min,
        window_seconds=60,
    ):
        _observability_counters["rate_limit_hits"] += 1
        _observability_counters["ws_failures"] += 1
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    session = _session_manager.get_owned_session(session_id, user_id)
    if session is None or not session.consent_acknowledged or session.status == "stopped":
        _observability_counters["expired_sessions_rejected"] += 1
        _observability_counters["ws_failures"] += 1
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    _observability_counters["concurrent_ws"] += 1

    audio_service = AudioService(sample_rate=16000)
    registry = get_provider_registry(settings)
    answer_service = AnswerGenerationService(
        registry=registry,
        context_manager=_context_manager,
    )

    try:
        stt_provider = registry.get_stt_provider()
        transcription = TranscriptionService(
            session_id=session.session_id,
            user_id=user_id,
            provider=stt_provider,
            audio_service=audio_service,
            classifier=_question_classifier,
            context_manager=_context_manager,
        )
        await transcription.start()
    except (ProviderNotReadyError, DeepgramSTTError) as exc:
        _observability_counters["provider_failures"] += 1
        _observability_counters["concurrent_ws"] = max(0, _observability_counters["concurrent_ws"] - 1)
        await websocket.send_json(
            {"type": "error", "code": "STT_NOT_CONFIGURED", "message": str(exc)}
        )
        await websocket.close(code=status.WS_1011_INTERNAL_ERROR)
        return

    _session_manager.mark_active(session.session_id, user_id)
    ws_send_lock = asyncio.Lock()

    async def safe_send(payload: dict[str, object]) -> None:
        async with ws_send_lock:
            await websocket.send_json(payload)

    await safe_send(
        {
            "type": "status.connection",
            "session_id": session.session_id,
            "state": "connected",
            "audio_source": session.audio_source,
            "stt_provider": stt_provider.name,
        }
    )

    paused = False
    stop_event = asyncio.Event()
    active_gen_task: asyncio.Task[None] | None = None
    generated_keys: set[tuple[str, AnswerMode]] = set()

    async def cancel_active_generation() -> None:
        nonlocal active_gen_task
        if active_gen_task is not None and not active_gen_task.done():
            active_gen_task.cancel()
            try:
                await active_gen_task
            except (asyncio.CancelledError, Exception):
                pass
        active_gen_task = None

    async def run_answer_stream(
        *,
        question_id: str,
        question_text: str,
        category: str,
        topic: str,
        intent: str,
        mode: AnswerMode,
    ) -> None:
        try:
            await safe_send(
                ProcessingStatusEvent(
                    session_id=session.session_id,
                    stage="generating",
                ).model_dump(mode="json")
            )
            async for evt in answer_service.stream_answer(
                session_id=session.session_id,
                user_id=user_id,
                question_id=question_id,
                question_text=question_text,
                category=category,
                topic=topic,
                intent=intent,
                target_role=session.target_role,
                mode=mode,
            ):
                if stop_event.is_set():
                    break
                if evt.get("type") == "answer.error":
                    _observability_counters["provider_failures"] += 1
                await safe_send(evt)
            if not stop_event.is_set():
                await safe_send(
                    ProcessingStatusEvent(
                        session_id=session.session_id,
                        stage="ready",
                    ).model_dump(mode="json")
                )
        except asyncio.CancelledError:
            raise
        except WebSocketDisconnect:
            stop_event.set()
        except Exception as exc:
            _observability_counters["provider_failures"] += 1
            logger.warning("Answer stream error for session %s: %s", session.session_id, exc)

    async def trigger_answer(
        *,
        question_id: str,
        question_text: str,
        category: str,
        topic: str,
        intent: str,
        mode: AnswerMode = "concise",
    ) -> None:
        nonlocal active_gen_task
        if not _rate_limiter.allow(
            scope="llm_gen",
            key=user_id,
            limit=settings.rate_limit_llm_per_min,
            window_seconds=60,
        ):
            _observability_counters["rate_limit_hits"] += 1
            await safe_send(
                {
                    "type": "answer.error",
                    "session_id": session.session_id,
                    "question_id": question_id,
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": "Answer generation rate limit exceeded. Wait a moment before asking again.",
                }
            )
            return

        key = (question_id, mode)
        if key in generated_keys:
            return
        generated_keys.add(key)
        await cancel_active_generation()
        active_gen_task = asyncio.create_task(
            run_answer_stream(
                question_id=question_id,
                question_text=question_text,
                category=category,
                topic=topic,
                intent=intent,
                mode=mode,
            )
        )

    async def receive_client_frames() -> None:
        nonlocal paused
        try:
            while not stop_event.is_set():
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    stop_event.set()
                    break

                raw_bytes = message.get("bytes")
                if raw_bytes is not None:
                    if paused:
                        continue
                    try:
                        await transcription.push_audio(raw_bytes)
                    except AudioValidationError as exc:
                        await safe_send(
                            {"type": "error", "code": "INVALID_AUDIO_FRAME", "message": str(exc)}
                        )
                    continue

                raw_text = message.get("text")
                if raw_text is not None:
                    try:
                        ctrl = json.loads(raw_text)
                    except json.JSONDecodeError:
                        continue
                    ctrl_type = ctrl.get("type")
                    if ctrl_type == "ping":
                        await safe_send({"type": "pong"})
                    elif ctrl_type == "control.pause":
                        paused = True
                        _session_manager.mark_paused(session.session_id, user_id)
                        await safe_send(
                            {"type": "status.audio", "state": "paused", "session_id": session.session_id}
                        )
                    elif ctrl_type == "control.resume":
                        paused = False
                        _session_manager.mark_active(session.session_id, user_id)
                        await safe_send(
                            {"type": "status.audio", "state": "listening", "session_id": session.session_id}
                        )
                    elif ctrl_type == "control.stop":
                        stop_event.set()
                        break
                    elif ctrl_type == "answer.cancel":
                        await cancel_active_generation()
                    elif ctrl_type == "answer.expand":
                        qid = ctrl.get("question_id")
                        turns = _context_manager.get_context(session.session_id, user_id)
                        target = next((t for t in reversed(turns) if t.question_id == qid), None)
                        if target is not None:
                            await trigger_answer(
                                question_id=target.question_id,
                                question_text=target.question_text,
                                category=target.category,
                                topic=target.topic,
                                intent=target.intent,
                                mode="expanded",
                            )
                    elif ctrl_type == "question.manual":
                        qtext = str(ctrl.get("question_text") or "").strip()
                        if 5 <= len(qtext) <= 1000:
                            last_turn = _context_manager.get_last_turn(session.session_id, user_id)
                            classified = _question_classifier.classify(
                                qtext,
                                has_prior_context=last_turn is not None,
                                last_category=cast(QuestionCategory, last_turn.category)
                                if last_turn is not None
                                else None,
                                last_topic=last_turn.topic if last_turn is not None else None,
                            )
                            qid = f"q_{uuid4().hex[:12]}"
                            detected = QuestionDetectedEvent(
                                session_id=session.session_id,
                                question_id=qid,
                                question_text=classified.sanitized_text,
                                category=classified.category,
                                topic=classified.topic,
                                intent=classified.intent,
                                confidence=classified.confidence,
                                timestamp=datetime.now(timezone.utc),
                                is_follow_up=classified.is_follow_up,
                                is_ambiguous=classified.is_ambiguous,
                                classification_latency_ms=0.0,
                            ).model_dump(mode="json")
                            await safe_send(detected)
                            turns = _context_manager.add_question(
                                session_id=session.session_id,
                                user_id=user_id,
                                turn=ContextTurn(
                                    question_id=qid,
                                    question_text=classified.sanitized_text,
                                    category=classified.category,
                                    topic=classified.topic,
                                    intent=classified.intent,
                                    is_follow_up=classified.is_follow_up,
                                ),
                            )
                            await safe_send(
                                ContextUpdatedEvent(
                                    session_id=session.session_id,
                                    context_size=len(turns),
                                    last_question_id=qid,
                                ).model_dump(mode="json")
                            )
                            await trigger_answer(
                                question_id=qid,
                                question_text=classified.sanitized_text,
                                category=classified.category,
                                topic=classified.topic,
                                intent=classified.intent,
                                mode="concise",
                            )
        except WebSocketDisconnect:
            stop_event.set()

    async def forward_stt_events() -> None:
        try:
            async for event in transcription.iter_structured_events():
                if stop_event.is_set():
                    break
                await safe_send(event)
                if event.get("type") == "question.detected":
                    await trigger_answer(
                        question_id=str(event["question_id"]),
                        question_text=str(event["question_text"]),
                        category=str(event["category"]),
                        topic=str(event["topic"]),
                        intent=str(event["intent"]),
                        mode="concise",
                    )
        except WebSocketDisconnect:
            stop_event.set()
        except Exception as exc:
            _observability_counters["provider_failures"] += 1
            logger.warning("STT stream error for session %s: %s", session.session_id, exc)
            try:
                await safe_send(
                    {"type": "error", "code": "STT_STREAM_ERROR", "message": "Transcription stream interrupted."}
                )
            except Exception:
                pass
            stop_event.set()

    recv_task = asyncio.create_task(receive_client_frames())
    stt_task = asyncio.create_task(forward_stt_events())

    try:
        _, pending = await asyncio.wait(
            {recv_task, stt_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        stop_event.set()
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    finally:
        _observability_counters["concurrent_ws"] = max(0, _observability_counters["concurrent_ws"] - 1)
        await cancel_active_generation()
        await transcription.stop()
        combined_metrics = {
            "audio": audio_service.snapshot_metrics(),
            "transcription": transcription.metrics.snapshot(),
            "answers": answer_service.metrics.snapshot(),
        }
        _session_manager.stop_session(session.session_id, user_id, metrics=combined_metrics)
        try:
            await safe_send(
                {
                    "type": "status.connection",
                    "session_id": session.session_id,
                    "state": "stopped",
                    "metrics": combined_metrics,
                }
            )
            await websocket.close()
        except Exception:
            pass
