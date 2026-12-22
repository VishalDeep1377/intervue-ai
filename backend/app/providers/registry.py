"""Provider registry so STT and LLM backends can be swapped via configuration."""

from collections.abc import Callable
import httpx

from app.config import Settings
from app.providers.base import LLMProvider, STTProvider
from app.providers.deepgram_stt import DeepgramSTTProvider
from app.providers.gemini_llm import GeminiLLMProvider
from app.providers.openai_llm import OpenAILLMProvider

_SHARED_HTTP_CLIENT: httpx.AsyncClient | None = None


def get_shared_http_client() -> httpx.AsyncClient:
    """Return a process-wide persistent httpx.AsyncClient for TLS/TCP connection reuse."""
    global _SHARED_HTTP_CLIENT
    if _SHARED_HTTP_CLIENT is None or _SHARED_HTTP_CLIENT.is_closed:
        _SHARED_HTTP_CLIENT = httpx.AsyncClient(
            limits=httpx.Limits(
                max_connections=40,
                max_keepalive_connections=20,
                keepalive_expiry=60.0,
            )
        )
    return _SHARED_HTTP_CLIENT


class ProviderNotReadyError(RuntimeError):
    """Raised when a configured provider adapter is not yet implemented or configured."""


class ProviderRegistry:
    """Resolves active and fallback providers from runtime configuration."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._stt_factories: dict[str, Callable[[], STTProvider]] = {}
        self._llm_factories: dict[str, Callable[[], LLMProvider]] = {}

        self.register_stt(
            "deepgram",
            lambda: DeepgramSTTProvider(
                api_key=self._settings.deepgram_api_key,
                model=self._settings.deepgram_model,
            ),
        )
        self.register_llm(
            "openai",
            lambda: OpenAILLMProvider(
                api_key=self._settings.openai_api_key,
                model=self._settings.openai_model,
                base_url=self._settings.openai_base_url,
                client=get_shared_http_client(),
            ),
        )
        self.register_llm(
            "gemini",
            lambda: GeminiLLMProvider(
                api_key=self._settings.gemini_api_key,
                model=self._settings.gemini_model,
                client=get_shared_http_client(),
            ),
        )

    def register_stt(self, name: str, factory: Callable[[], STTProvider]) -> None:
        self._stt_factories[name] = factory

    def register_llm(self, name: str, factory: Callable[[], LLMProvider]) -> None:
        self._llm_factories[name] = factory

    def describe_configuration(self) -> dict[str, object]:
        """Return non-secret provider selection summary for health/diagnostics."""
        return {
            "stt_provider": self._settings.stt_provider,
            "stt_model": (
                self._settings.deepgram_model
                if self._settings.stt_provider == "deepgram"
                else "streaming"
            ),
            "stt_configured": bool(
                self._settings.deepgram_api_key
                if self._settings.stt_provider == "deepgram"
                else self._settings.assemblyai_api_key
            ),
            "llm_provider": self._settings.llm_provider,
            "llm_model": (
                self._settings.openai_model
                if self._settings.llm_provider == "openai"
                else self._settings.gemini_model
            ),
            "llm_configured": bool(
                self._settings.openai_api_key
                if self._settings.llm_provider == "openai"
                else self._settings.gemini_api_key
            ),
            "llm_fallback_provider": self._settings.llm_fallback_provider,
            "llm_fallback_configured": bool(
                self._settings.gemini_api_key
                if self._settings.llm_fallback_provider == "gemini"
                else self._settings.openai_api_key
                if self._settings.llm_fallback_provider == "openai"
                else False
            ),
            "registered_stt": sorted(self._stt_factories.keys()),
            "registered_llm": sorted(self._llm_factories.keys()),
        }

    def get_stt_provider(self) -> STTProvider:
        factory = self._stt_factories.get(self._settings.stt_provider)
        if factory is None:
            raise ProviderNotReadyError(
                f"STT provider '{self._settings.stt_provider}' is not registered yet."
            )
        return factory()

    def get_llm_provider(self, *, use_fallback: bool = False) -> LLMProvider:
        target = (
            self._settings.llm_fallback_provider if use_fallback else self._settings.llm_provider
        )
        if target == "none":
            raise ProviderNotReadyError("No LLM fallback provider is configured.")
        factory = self._llm_factories.get(target)
        if factory is None:
            raise ProviderNotReadyError(
                f"LLM provider '{target}' is not registered."
            )
        return factory()
