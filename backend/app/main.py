"""FastAPI application entry point with correlation IDs, redaction, and graceful shutdown."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
import re
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.sessions import router as sessions_router
from app.api.sessions import ws_router as sessions_ws_router
from app.config import get_settings, validate_production_settings
from app.providers.registry import get_shared_http_client

_SENSITIVE_QUERY_RE = re.compile(r"(ticket|token|api_key)=[^&\s]+", re.IGNORECASE)


class SecretRedactionFilter(logging.Filter):
    """Redact WebSocket tickets and tokens from application and access log messages/args."""

    @staticmethod
    def _redact(value: object) -> object:
        if isinstance(value, str):
            return _SENSITIVE_QUERY_RE.sub(r"\1=[REDACTED]", value)
        return value

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._redact(a) for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: self._redact(v) for k, v in record.args.items()}
        return True


def _configure_logging() -> None:
    root = logging.getLogger()
    if not any(isinstance(f, SecretRedactionFilter) for f in root.filters):
        root.addFilter(SecretRedactionFilter())


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    validate_production_settings(settings)
    _configure_logging()
    yield
    client = get_shared_http_client()
    if not client.is_closed:
        await client.aclose()


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def correlation_id_middleware(request: Request, call_next) -> Response:
        req_id = request.headers.get("x-request-id") or f"req_{uuid4().hex[:12]}"
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    app.include_router(health_router)
    app.include_router(sessions_router)
    app.include_router(sessions_ws_router)
    return app


app = create_app()
