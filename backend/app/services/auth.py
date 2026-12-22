"""Authentication and WebSocket token verification for the copilot backend."""

from dataclasses import dataclass
import jwt
from jwt import ExpiredSignatureError, InvalidTokenError
from fastapi import HTTPException, status

from app.config import Settings


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """Verified caller identity derived from Supabase JWT or explicit non-production demo mode."""

    user_id: str
    email: str | None = None
    is_demo: bool = False


def verify_bearer_token(token: str | None, settings: Settings) -> AuthenticatedUser:
    """Verify a Supabase JWT bearer token (signature, exp, aud, and iss when configured)."""
    if settings.demo_mode and not token:
        if settings.environment == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "DEMO_DISABLED_IN_PROD",
                    "message": "Demo authentication bypass is forbidden in production.",
                },
            )
        return AuthenticatedUser(user_id="demo-user", email="demo@local.test", is_demo=True)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHENTICATED", "message": "Missing authentication token."},
        )

    if not settings.supabase_jwt_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "AUTH_NOT_CONFIGURED",
                "message": "SUPABASE_JWT_SECRET is not configured on the copilot service.",
            },
        )

    decode_kwargs: dict[str, object] = {
        "algorithms": ["HS256"],
        "audience": "authenticated",
        "options": {"require": ["exp", "sub"]},
    }
    if settings.supabase_url:
        decode_kwargs["issuer"] = f"{settings.supabase_url.rstrip('/')}/auth/v1"

    try:
        payload = jwt.decode(token, settings.supabase_jwt_secret, **decode_kwargs)  # type: ignore[arg-type]
    except ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_EXPIRED", "message": "Session token has expired."},
        ) from exc
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": "Session token is invalid."},
        ) from exc

    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_TOKEN", "message": "Token subject is missing."},
        )

    email = payload.get("email") if isinstance(payload.get("email"), str) else None
    return AuthenticatedUser(user_id=user_id, email=email, is_demo=False)
