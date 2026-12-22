"""Browser-level E2E tests for INTERVUE AI (Chrome & Edge) using mocked external STT/LLM."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from unittest.mock import patch

import httpx
from playwright.sync_api import sync_playwright
import uvicorn

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings
from app.main import create_app
from app.providers.base import LLMMessage, LLMProvider, LLMStreamConfig, STTProvider, TranscriptEvent


class E2EMockSTT(STTProvider):
    name = "mock-stt"

    def __init__(self) -> None:
        self._queue: asyncio.Queue[TranscriptEvent | None] = asyncio.Queue()
        self._frames = 0

    async def connect(self, *, sample_rate: int = 16000, keyterms: list[str] | None = None) -> None:
        return

    async def send_audio(self, pcm_chunk: bytes) -> None:
        self._frames += 1
        if self._frames == 2:
            await self._queue.put(
                TranscriptEvent(
                    text="Explain the difference between",
                    is_final=False,
                    speaker="speaker_0",
                )
            )
        elif self._frames == 4:
            await self._queue.put(
                TranscriptEvent(
                    text="Explain the difference between authentication and authorization?",
                    is_final=True,
                    speech_final=True,
                    speaker="speaker_0",
                    confidence=0.97,
                )
            )

    async def receive_events(self) -> AsyncIterator[TranscriptEvent]:
        while True:
            item = await self._queue.get()
            if item is None:
                break
            yield item

    async def close(self) -> None:
        await self._queue.put(None)


class E2EMockLLM(LLMProvider):
    name = "openai"
    model = "gpt-4.1-mini"

    async def stream_completion(
        self,
        messages: list[LLMMessage],
        config: LLMStreamConfig | None = None,
    ) -> AsyncIterator[str]:
        is_expanded = any("thorough, detailed explanation" in m.content for m in messages if m.role == "system")
        tokens = (
            ["Detailed breakdown: ", "Authentication uses credentials/JWTs; ", "Authorization enforces RBAC/ABAC policies."]
            if is_expanded
            else ["Authentication verifies identity. ", "Authorization verifies permissions."]
        )
        for tok in tokens:
            await asyncio.sleep(0.03)
            yield tok

    async def healthcheck(self) -> bool:
        return True


def wait_for_http(url: str, timeout_s: float = 25.0) -> None:
    deadline = time.time() + timeout_s
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=2.0, trust_env=False)
            if r.status_code < 500:
                return
        except Exception as exc:
            last_err = exc
        time.sleep(0.3)
    raise TimeoutError(f"Endpoint {url} did not respond within {timeout_s}s (last_err={last_err})")


def run_browser_journey(browser_name: str, executable_path: str) -> None:
    print(f"\n[E2E] Running browser journey on {browser_name}...")
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=executable_path,
            headless=True,
            args=[
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
            ],
        )
        context = browser.new_context(permissions=["microphone", "clipboard-read", "clipboard-write"])
        page = context.new_page()

        # 1. Login (demo mode) -> Dashboard
        page.goto("http://localhost:3000/login", wait_until="networkidle")
        page.fill('input[type="email"]', "candidate@test.local")
        page.fill('input[type="password"]', "password123")
        page.get_by_role("button", name="Sign in").click()
        page.wait_for_url("**/dashboard", timeout=10000)
        assert "Demo mode" in page.content()

        # 2. Progress empty state
        page.goto("http://localhost:3000/progress", wait_until="networkidle")
        assert "No saved practice sessions yet" in page.content()

        # 3. Copilot session lifecycle
        page.goto("http://localhost:3000/copilot", wait_until="networkidle")
        start_btn = page.get_by_role("button", name="Start permitted audio session")
        assert start_btn.is_disabled()

        page.locator('input[type="checkbox"]').check()
        assert start_btn.is_enabled()
        start_btn.click()

        # Wait for WS + Audio + Transcription + Answer completion
        page.get_by_text("WS: connected").wait_for(timeout=10000)
        page.get_by_text("Explain the difference between authentication and authorization?").first.wait_for(timeout=10000)
        page.get_by_text("General Technical").first.wait_for(timeout=5000)
        page.get_by_text("Authentication verifies identity. Authorization verifies permissions.").first.wait_for(timeout=10000)

        # Test Copy & Expand
        page.get_by_role("button", name="Copy").first.click()
        page.get_by_role("button", name="Copied").wait_for(timeout=3000)

        page.get_by_role("button", name="Expand").first.click()
        page.get_by_text("Authorization enforces RBAC/ABAC policies.").first.wait_for(timeout=10000)

        # Test Follow-up question
        page.fill('input[placeholder="Ask a follow-up question..."]', "What about JWTs in that?")
        page.get_by_role("button", name="Ask").click()
        page.get_by_text("Follow-up").first.wait_for(timeout=10000)

        # Test Stop & Clear session
        page.get_by_role("button", name="Stop audio").click()
        page.get_by_text("State: stopped").wait_for(timeout=5000)
        page.get_by_role("button", name="Clear session").click()
        page.get_by_text("State: idle").wait_for(timeout=5000)

        browser.close()
    print(f"[E2E] {browser_name} passed!")


def main() -> None:
    settings = Settings(NEXT_PUBLIC_DEMO_MODE=True)

    class FakeRegistry:
        def __init__(self, _s: Settings) -> None:
            pass

        def describe_configuration(self) -> dict[str, object]:
            return {"stt_provider": "mock-stt", "llm_provider": "openai"}

        def get_stt_provider(self) -> STTProvider:
            return E2EMockSTT()

        def get_llm_provider(self, *, use_fallback: bool = False) -> LLMProvider:
            return E2EMockLLM()

    next_proc = subprocess.Popen(
        ["npm.cmd", "run", "start", "--", "-p", "3000"],
        cwd=str(REPO_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "NEXT_PUBLIC_DEMO_MODE": "true"},
    )

    try:
        with (
            patch("app.api.sessions.get_settings", return_value=settings),
            patch("app.api.sessions.get_provider_registry", side_effect=lambda s: FakeRegistry(s)),
        ):
            app = create_app()
            config = uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="warning")
            server = uvicorn.Server(config)
            api_thread = threading.Thread(target=server.run, daemon=True)
            api_thread.start()

            wait_for_http("http://127.0.0.1:8000/health", timeout_s=15.0)
            wait_for_http("http://127.0.0.1:3000/login", timeout_s=25.0)

            # Verify health endpoint
            health = httpx.get("http://127.0.0.1:8000/health", timeout=5.0)
            assert health.status_code == 200

            browsers = [
                ("Google Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
                ("Microsoft Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
            ]
            for name, exe in browsers:
                if Path(exe).exists():
                    run_browser_journey(name, exe)
                else:
                    print(f"[E2E] Skipping {name} (not found at {exe})")

            server.should_exit = True
            api_thread.join(timeout=5.0)
    finally:
        next_proc.terminate()
        try:
            next_proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            next_proc.kill()


if __name__ == "__main__":
    main()
