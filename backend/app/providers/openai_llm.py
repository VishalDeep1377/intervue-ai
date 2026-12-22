"""OpenAI streaming LLM provider (gpt-4.1-mini) using persistent httpx connection pooling."""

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


class OpenAILLMProvider(LLMProvider):
    """Streaming adapter for OpenAI-compatible `/chat/completions` APIs."""

    name = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gpt-4.1-mini",
        base_url: str = "https://api.openai.com/v1",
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
            raise LLMProviderError("AI_API_KEY is not configured for OpenAILLMProvider.")

        cfg = config or LLMStreamConfig()
        payload = {
            "model": self.model,
            "temperature": cfg.temperature,
            "max_tokens": cfg.max_tokens,
            "stream": True,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with self._client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=httpx.Timeout(cfg.timeout_seconds, connect=5.0),
            ) as response:
                if response.status_code >= 400:
                    raise map_http_status_error(self.name, response.status_code)

                emitted = False
                async for data_line in iter_sse_data_lines(response):
                    if data_line == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_line)
                    except json.JSONDecodeError as exc:
                        raise LLMInvalidResponseError("Malformed JSON chunk from OpenAI stream.") from exc

                    choices = chunk.get("choices")
                    if not isinstance(choices, list) or not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content")
                    if isinstance(text, str) and text:
                        emitted = True
                        yield text

                if not emitted:
                    raise LLMInvalidResponseError("OpenAI stream completed without any text tokens.")
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"OpenAI request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"OpenAI HTTP error: {exc}") from exc

    async def healthcheck(self) -> bool:
        return bool(self._api_key)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
