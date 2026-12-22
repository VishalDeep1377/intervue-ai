"""Shared HTTP/SSE streaming utilities and typed errors for LLM providers."""

from __future__ import annotations

from collections.abc import AsyncIterator
import httpx


class LLMProviderError(RuntimeError):
    """Base error raised by any LLM provider."""

    code: str = "LLM_PROVIDER_ERROR"


class LLMTimeoutError(LLMProviderError):
    code = "LLM_TIMEOUT"


class LLMRateLimitError(LLMProviderError):
    code = "LLM_RATE_LIMIT"


class LLMInvalidResponseError(LLMProviderError):
    code = "LLM_INVALID_RESPONSE"


def map_http_status_error(provider_name: str, status_code: int) -> LLMProviderError:
    """Map upstream HTTP status codes to typed LLMProviderError subclasses."""
    if status_code == 429:
        return LLMRateLimitError(f"{provider_name} rate limit exceeded (429).")
    if status_code in (408, 504):
        return LLMTimeoutError(f"{provider_name} request timed out ({status_code}).")
    return LLMProviderError(f"{provider_name} request failed with HTTP {status_code}.")


async def iter_sse_data_lines(response: httpx.Response) -> AsyncIterator[str]:
    """Yield raw `data:` payloads from an SSE HTTP response stream."""
    async for line in response.aiter_lines():
        if not line:
            continue
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload:
                yield payload
