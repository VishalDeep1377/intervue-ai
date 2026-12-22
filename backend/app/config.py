"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the FastAPI real-time copilot service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "INTERVUE AI Real-Time Copilot"
    environment: Literal["development", "staging", "production"] = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = "http://localhost:3000"

    # Auth / Supabase JWT verification
    demo_mode: bool = Field(default=True, validation_alias="NEXT_PUBLIC_DEMO_MODE")
    supabase_url: str = Field(default="", validation_alias="NEXT_PUBLIC_SUPABASE_URL")
    supabase_jwt_secret: str = Field(default="", validation_alias="SUPABASE_JWT_SECRET")

    # Distributed session & rate-limit store (required in production)
    redis_url: str = ""
    session_ttl_seconds: int = 5400
    context_ttl_seconds: int = 5400
    ws_ticket_ttl_seconds: int = 60
    trusted_proxy_ips: str = ""

    # Rate limits (requests per 60-second window)
    rate_limit_session_create_per_min: int = 10
    rate_limit_ws_connect_per_min: int = 20
    rate_limit_llm_per_min: int = 25

    # Provider selection (swappable without code changes)
    stt_provider: Literal["deepgram", "assemblyai"] = "deepgram"
    llm_provider: Literal["openai", "gemini"] = "openai"
    llm_fallback_provider: Literal["gemini", "openai", "none"] = "gemini"

    # STT credentials
    deepgram_api_key: str = ""
    deepgram_model: str = "nova-3"
    assemblyai_api_key: str = ""

    # LLM credentials
    openai_api_key: str = Field(default="", validation_alias="AI_API_KEY")
    openai_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias="AI_BASE_URL",
    )
    openai_model: str = Field(default="gpt-4.1-mini", validation_alias="AI_MODEL")

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Session & privacy controls
    max_session_duration_seconds: int = 5400
    ws_heartbeat_seconds: int = 20

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def trusted_proxy_list(self) -> list[str]:
        return [ip.strip() for ip in self.trusted_proxy_ips.split(",") if ip.strip()]


def validate_production_settings(settings: Settings) -> None:
    """Fail fast at startup if production is missing mandatory security/infra settings."""
    if settings.environment != "production":
        return

    errors: list[str] = []
    if settings.demo_mode:
        errors.append("NEXT_PUBLIC_DEMO_MODE must be false in production.")
    if not settings.redis_url:
        errors.append("REDIS_URL is required in production.")
    if not settings.supabase_url:
        errors.append("NEXT_PUBLIC_SUPABASE_URL is required in production.")
    if not settings.supabase_jwt_secret:
        errors.append("SUPABASE_JWT_SECRET is required in production.")
    if settings.stt_provider == "deepgram" and not settings.deepgram_api_key:
        errors.append("DEEPGRAM_API_KEY is required in production.")
    if settings.llm_provider == "openai" and not settings.openai_api_key:
        errors.append("AI_API_KEY is required in production.")
    if any("localhost" in origin for origin in settings.cors_origin_list):
        errors.append("CORS_ORIGINS must not contain localhost in production.")

    if errors:
        raise RuntimeError("Invalid production configuration: " + " ".join(errors))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
