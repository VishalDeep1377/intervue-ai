"""Google Gemini streaming LLM provider (gemini-2.5-flash) for fallback or primary use."""

from __future__ import annotations

from collections.abc import AsyncIterator
import json
import httpx

from app.providers.base import LLMMessage, LLMProvider, LLMStreamConfig
from app.providers.llm_common import (
    LLMInvalidResponseError,
    LLMProviderError,
    LLMTimeoutError,
    iter_sse_data_lines,
    map_http_status_error,
)


class GeminiLLMProvider(LLMProvider):
    """Streaming adapter for Gemini `streamGenerateContent?alt=sse` REST API."""

    name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-2.5-flash",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self._base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10)
        )

    async def stream_completion(
        self,
        messages: list[LLMMessage],
        config: LLMStreamConfig | None = None,
    ) -> AsyncIterator[str]:
        if not self._api_key:
            raise LLMProviderError("GEMINI_API_KEY is not configured for GeminiLLMProvider.")

        cfg = config or LLMStreamConfig()
        system_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != "system"
        ]

        payload: dict[str, object] = {
            "contents": contents,
            "generationConfig": {
                "temperature": cfg.temperature,
                "maxOutputTokens": cfg.max_tokens,
                "thinkingConfig": {"thinkingBudget": 0},
            },
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        url = f"{self._base_url}/models/{self.model}:streamGenerateContent?alt=sse"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }

        try:
            async with self._client.stream(
                "POST",
                url,
                headers=headers,
                json=payload,
                timeout=httpx.Timeout(cfg.timeout_seconds, connect=5.0),
            ) as response:
                if response.status_code >= 400:
                    raise map_http_status_error(self.name, response.status_code)

                emitted = False
                async for data_line in iter_sse_data_lines(response):
                    try:
                        chunk = json.loads(data_line)
                    except json.JSONDecodeError as exc:
                        raise LLMInvalidResponseError("Malformed JSON chunk from Gemini stream.") from exc

                    candidates = chunk.get("candidates")
                    if not isinstance(candidates, list) or not candidates:
                        continue
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    for part in parts:
                        text = part.get("text") if isinstance(part, dict) else None
                        if isinstance(text, str) and text:
                            emitted = True
                            yield text

                if not emitted:
                    raise LLMInvalidResponseError("Gemini stream completed without any text tokens.")
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Gemini request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Gemini HTTP error: {exc}") from exc

    async def healthcheck(self) -> bool:
        return bool(self._api_key)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
