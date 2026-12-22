# Real-Time AI Interview Copilot Architecture (Phase 1)

**Status:** Phase 1 Architecture & Provider Specification  
**Scope:** Hybrid Next.js 15 + Python FastAPI Real-Time Copilot Service

---

## 1. Hybrid Architecture Decision

INTERVUE AI retains **Next.js 15 (App Router)** for the web UI, authentication UX, marketing/legal pages, and existing REST/billing routes, while introducing **Python FastAPI** (`backend/`) as a separate real-time WebSocket & AI orchestration service.

- **Why separate FastAPI?** Long-lived bidirectional binary audio WebSockets, async STT streaming, VAD framing, and low-latency LLM token fan-out are poorly suited to serverless Next.js route handlers.
- **Provider Independence:** `backend/app/providers/base.py` defines abstract `STTProvider` and `LLMProvider` interfaces, resolved by `ProviderRegistry` (`backend/app/providers/registry.py`) via environment variables (`STT_PROVIDER`, `LLM_PROVIDER`, `LLM_FALLBACK_PROVIDER`) so providers can be swapped without rewriting application logic.

---

## 2. Official Provider Evaluation

### 2.1 Speech-to-Text (STT): Deepgram Nova-3 vs. AssemblyAI Streaming

| Dimension | Deepgram Nova-3 (Streaming WSS) | AssemblyAI Streaming (`STT-3.7-Realtime` / `-Agent`) |
|---|---|---|
| **Protocol** | `wss://api.deepgram.com/v1/listen` | WebSocket real-time API |
| **Documented Latency** | Sub-300 ms interim transcripts | ~150–300 ms p50 word emission |
| **Streaming Features** | `interim_results=true`, `smart_format=true`, `diarize=true`, Keyterm Prompting | Partial & Final transcripts, 400-char prompt context, built-in end-of-turn (`-Agent`), 32 languages |
| **Accuracy / WER** | Strong speed-optimized conversational WER; Keyterm Prompting boosts CS/technical vocabulary | Top-tier semantic WER and lower missed-entity rates in comparative benchmarks |
| **Pricing Model** | ~$0.0048–$0.0077/min (monolingual PAYG), **billed per second of audio** (no silence rounding) | $0.30/hr (`Realtime`) or $0.45/hr (`-Agent`), **billed per open WebSocket duration** (including silence) |

**Phase 1 Selection:** **Deepgram Nova-3** as default `STT_PROVIDER=deepgram`, with `AssemblyAI` supported as a swappable `STTProvider` adapter. Per-second audio billing avoids paying for idle interview silence, and Keyterm Prompting improves technical terminology accuracy.

### 2.2 LLM Answer Generation: OpenAI GPT-4.1-mini vs. Gemini 2.5 Flash

| Dimension | OpenAI `gpt-4.1-mini` | OpenAI `gpt-4o-mini` | Google `gemini-2.5-flash` |
|---|---|---|---|
| **Streaming** | SSE (`stream: true`) | SSE (`stream: true`) | `generateContentStream` |
| **Context / Output** | 1M input / 32K output | 128K input / 16K output | 1M input / 65K output |
| **Documented Latency (TTFT)** | ~1.0–1.25s median aggregate TTFT | Low-latency lightweight tier | ~0.9–1.35s median aggregate TTFT (higher if thinking budget > 0) |
| **Pricing (per 1M tokens)** | $0.40 input / $1.60 output | $0.15 input / $0.60 output | ~$0.30 input / ~$2.50 output |
| **Strengths** | Strong instruction following (~84.1% IFEval), strict schemas, fast non-reasoning stream | Lowest cost for classification / routing | Native multimodality + optional thinking tokens (disable thinking budget for live speed) |

**Phase 1 Selection:** **OpenAI `gpt-4.1-mini`** as primary `LLM_PROVIDER=openai` and **Google `gemini-2.5-flash`** (with thinking budget disabled for live responses) as `LLM_FALLBACK_PROVIDER=gemini`.

---

## 3. Complete Audio-to-Answer Pipeline & Latency Bottlenecks

```text
[1. Browser Audio Capture] -> [2. WSS Transport] -> [3. FastAPI Audio/VAD] -> [4. Streaming STT]
       (100ms PCM)              (TLS/WSS)             (Frame validation)      (Interim + Final)
                                                                                     |
[7. Companion UI Render]  <- [6. LLM Token Stream] <- [5. Question Detector + Context Manager]
  (rAF batched markdown)        (TTFT + tokens/s)       (Heuristic + fast boundary check)
```

### Biggest Potential Latency Bottlenecks
1. **LLM Time-to-First-Token (TTFT):** Typically ~0.9–1.3s — the single largest component of end-to-end latency. Mitigated by keeping system prompts compact (<400 tokens), capping initial live answers (~250 tokens), and disabling thinking tokens on Gemini fallback.
2. **Question-Boundary Waiting:** Waiting for a full 1–2s silence timeout before triggering the LLM adds artificial delay. Mitigated by combining `interim_results` + `speech_final` + interrogative heuristics.
3. **Audio Chunk Buffering & Re-encoding:** Large chunks or MP3/WebM muxing add 300–800ms. Mitigated by streaming raw **100 ms `linear16` 16 kHz mono PCM** frames via `AudioWorklet`.
4. **Per-Utterance Handshakes:** Opening new STT/LLM connections per question adds TLS overhead. Mitigated by keeping a persistent STT WebSocket and persistent `httpx` / `AsyncOpenAI` connection pools.

---

## 4. Audio Permissions, Session Security, Privacy & Data Retention

- **Explicit Permissions & Consent:** Browser prompts for `getDisplayMedia` (tab audio) and/or `getUserMedia` (microphone) only when the user starts a session, after acknowledging a consent notice (`consent_acknowledged: true` enforced by `POST /api/v1/copilot/sessions`).
- **No Stealth or Bypass:** No screen-sharing evasion, window-hiding, or proctoring-bypass techniques are implemented. A persistent capture indicator and immediate Stop button remain visible.
- **Session Security:** FastAPI verifies Supabase JWTs (`HS256` via `SUPABASE_JWT_SECRET`, bypassed only when `NEXT_PUBLIC_DEMO_MODE=true` without a token for local demo) and enforces `user_id` ownership on every REST call and WebSocket handshake (`WS_1008_POLICY_VIOLATION` on mismatch).
- **Privacy & Data Retention:**
  - **Raw Audio:** Streamed in memory to STT and immediately discarded — **never** persisted to disk or object storage.
  - **Transcripts:** Ephemeral in-memory by default (`retain_transcript: false`).
  - **Deletion:** `DELETE /api/v1/copilot/sessions/{session_id}` immediately purges session state.
