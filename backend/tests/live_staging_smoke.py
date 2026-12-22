"""Live staging smoke verification script (run ONLY after provisioning staging credentials).

Tests real Redis, Deepgram Nova-3, OpenAI gpt-4.1-mini, and Gemini 2.5-flash connectivity
using minimal single-request probes without printing any secret values.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import struct
import sys
import time

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings
from app.providers.base import LLMMessage, LLMStreamConfig
from app.providers.deepgram_stt import DeepgramSTTProvider
from app.providers.gemini_llm import GeminiLLMProvider
from app.providers.openai_llm import OpenAILLMProvider
from app.services.redis_store import WSTicketStore, build_redis_client, check_redis_health


def make_silence_pcm(frames: int = 5) -> list[bytes]:
    frame = struct.pack("<" + "h" * 1600, *([0] * 1600))
    return [frame for _ in range(frames)]


async def main() -> int:
    settings = get_settings()
    print("=== INTERVUE AI Live Staging Smoke Check ===")
    print(f"Environment: {settings.environment}")

    # 1. Redis
    redis_client = build_redis_client(settings.redis_url)
    r_health = check_redis_health(redis_client)
    print(f"Redis health: {r_health}")
    if r_health.get("status") != "ok":
        print("BLOCKED: Redis is not reachable. Set REDIS_URL (redis:// or rediss://).")
        return 2

    tickets = WSTicketStore(client=redis_client, ttl_seconds=30, fail_closed=True)
    t = tickets.issue(session_id="staging_smoke", user_id="staging_user")
    assert tickets.consume(ticket=t, session_id="staging_smoke") == "staging_user"
    assert tickets.consume(ticket=t, session_id="staging_smoke") is None
    print("Redis atomic WS ticket check: PASS")

    # 2. Deepgram Nova-3
    if not settings.deepgram_api_key:
        print("Deepgram check: BLOCKED (DEEPGRAM_API_KEY not set)")
    else:
        t0 = time.perf_counter()
        dg = DeepgramSTTProvider(api_key=settings.deepgram_api_key, model=settings.deepgram_model)
        await dg.connect(sample_rate=16000)
        for chunk in make_silence_pcm():
            await dg.send_audio(chunk)
        await dg.close()
        print(f"Deepgram WSS handshake + stream close: PASS ({(time.perf_counter() - t0)*1000:.1f} ms)")

    # 3. OpenAI gpt-4.1-mini
    if not settings.openai_api_key:
        print("OpenAI check: BLOCKED (AI_API_KEY not set)")
    else:
        oa = OpenAILLMProvider(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            base_url=settings.openai_base_url,
        )
        t0 = time.perf_counter()
        ttft: float | None = None
        tokens = 0
        async for _ in oa.stream_completion(
            [LLMMessage(role="user", content="Reply with one word: ready.")],
            LLMStreamConfig(max_tokens=10, timeout_seconds=10.0),
        ):
            if ttft is None:
                ttft = (time.perf_counter() - t0) * 1000.0
            tokens += 1
        total = (time.perf_counter() - t0) * 1000.0
        await oa.aclose()
        print(f"OpenAI streaming: PASS (TTFT={ttft:.1f} ms, total={total:.1f} ms, chunks={tokens})")

    # 4. Gemini 2.5-flash fallback
    if not settings.gemini_api_key:
        print("Gemini check: BLOCKED (GEMINI_API_KEY not set)")
    else:
        gm = GeminiLLMProvider(api_key=settings.gemini_api_key, model=settings.gemini_model)
        t0 = time.perf_counter()
        ttft = None
        tokens = 0
        async for _ in gm.stream_completion(
            [LLMMessage(role="user", content="Reply with one word: ready.")],
            LLMStreamConfig(max_tokens=10, timeout_seconds=10.0),
        ):
            if ttft is None:
                ttft = (time.perf_counter() - t0) * 1000.0
            tokens += 1
        total = (time.perf_counter() - t0) * 1000.0
        await gm.aclose()
        print(f"Gemini streaming: PASS (TTFT={ttft:.1f} ms, total={total:.1f} ms, chunks={tokens})")

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
