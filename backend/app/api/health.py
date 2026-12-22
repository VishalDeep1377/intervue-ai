"""Minimal public liveness and readiness endpoints (no secret or topology leakage)."""

from fastapi import APIRouter, Depends, Response, status

from app.config import Settings, get_settings
from app.services.redis_store import build_redis_client, check_redis_health

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    """Public liveness probe."""
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness(
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Public readiness probe; checks Redis when in production."""
    if settings.environment == "production" or settings.redis_url:
        client = build_redis_client(settings.redis_url)
        redis_status = check_redis_health(client)
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        if redis_status.get("status") != "ok":
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return {"status": "not_ready"}
    return {"status": "ready"}


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Minimal public health endpoint (detailed diagnostics require auth)."""
    return {"status": "ok"}
