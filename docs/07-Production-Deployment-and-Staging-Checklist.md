# Production Deployment Architecture & Staging Verification Checklist

## 1. Production Deployment Architecture

```mermaid
flowchart LR
    User[Browser Client] -->|HTTPS| NextJS[Next.js 15 Frontend]
    User -->|WSS + Single-Use Ticket| LB[TLS Reverse Proxy]
    LB -->|HTTP / WS| FastAPI[FastAPI Docker Container]
    NextJS -->|Auth & RLS Queries| Supabase[(Supabase Auth + PostgreSQL)]
    NextJS -->|Signed Webhook| Razorpay[Razorpay]
    FastAPI <-->|TLS / TCP| Redis[(Redis: Sessions, Context, Tickets, Rate Limits)]
    FastAPI <-->|WSS| Deepgram[Deepgram Nova-3 STT]
    FastAPI <-->|HTTPS SSE| OpenAI[OpenAI gpt-4.1-mini]
    FastAPI -.->|Fallback HTTPS SSE| Gemini[Google Gemini 2.5 Flash]
```

### Transport & Security Requirements
- **HTTPS & WSS Only:** Terminate TLS 1.2+ at your reverse proxy/load balancer. Set `NEXT_PUBLIC_APP_URL=https://<frontend-domain>`, `NEXT_PUBLIC_FASTAPI_BACKEND_URL=https://<api-domain>`, and `NEXT_PUBLIC_WS_BACKEND_URL=wss://<api-domain>`.
- **Fail-Closed Redis in Production:** When `ENVIRONMENT=production`, `RateLimiter` and `WSTicketStore` fail closed if Redis is unreachable (never silently falling back to process-local memory). Startup validation (`validate_production_settings`) aborts boot if `REDIS_URL`, `SUPABASE_JWT_SECRET`, `NEXT_PUBLIC_SUPABASE_URL`, `DEEPGRAM_API_KEY`, or `AI_API_KEY` are missing, or if `NEXT_PUBLIC_DEMO_MODE=true`.
- **Trusted Proxy Headers:** Configure `TRUSTED_PROXY_IPS` to your load balancer's IP/CIDR so `X-Forwarded-For` cannot be spoofed by clients.

---

## 2. Docker Build & Run (FastAPI Backend)

Build from `backend/`:
```bash
docker build -t intervue-copilot-api:latest ./backend
```

Run with environment file (never bake `.env` into the image):
```bash
docker run --rm -p 8000:8000 --env-file backend/.env intervue-copilot-api:latest
```

Probes:
- Liveness: `GET /health/live` → `{"status":"alive"}`
- Readiness: `GET /health/ready` → `{"status":"ready"}` (or `503` if Redis is unreachable)
- Protected observability: `GET /api/v1/copilot/observability` (requires valid Supabase JWT)

---

## 3. Staging Verification Checklist (Execute With Live Credentials)

1. **Docker & Startup:**
   - [ ] `docker build -t intervue-copilot-api:latest ./backend` succeeds and runs as non-root `appuser`.
   - [ ] Container refuses to start in `ENVIRONMENT=production` if `REDIS_URL` or `SUPABASE_JWT_SECRET` is missing.
   - [ ] `GET /health/live` returns `200` and `GET /health/ready` returns `200`.
2. **Redis Multi-Worker & Failure Behavior:**
   - [ ] Create session on worker A, connect/read on worker B using the same Redis instance.
   - [ ] Stop Redis temporarily → verify `RateLimiter` / `WSTicketStore` fail closed (`503`) rather than falling back to local memory.
3. **Supabase Auth & RLS:**
   - [ ] Apply `supabase/migrations/0001_initial_schema.sql` and `0002_security_and_billing_hardening.sql`.
   - [ ] Confirm `audit_events` and `billing_webhook_events` deny `anon`/`authenticated` PostgREST queries.
   - [ ] Confirm User A cannot read User B's `practice_sessions`, `feedback_reports`, or `copilot` sessions.
4. **WebSocket Tickets & Reconnect:**
   - [ ] Create session → verify WS connects with `?ticket=...` (no JWT in URL).
   - [ ] Replay same ticket → verify `WS_1008_POLICY_VIOLATION` rejection.
   - [ ] Simulate brief network drop → verify frontend fetches fresh ticket via `POST /sessions/{id}/ws-ticket` and reconnects.
5. **Live Providers (Deepgram, OpenAI, Gemini Fallback):**
   - [ ] Speak technical & follow-up questions in Chrome and Edge → record real p50/p95 STT and LLM TTFT.
   - [ ] Temporarily invalidate `AI_API_KEY` → verify `GeminiLLMProvider` fallback activates cleanly.
6. **Billing Webhook (if payments enabled):**
   - [ ] Deliver signed Razorpay `payment.captured` webhook → verify credits granted once.
   - [ ] Replay exact same webhook event → verify `duplicate_ignored` and no double credit.
7. **Privacy & Retention:**
   - [ ] Verify no raw audio files are written and logs contain `[REDACTED]` for any ticket/token query params.
   - [ ] Click **Clear session** → verify `DELETE /api/v1/copilot/sessions/{id}` purges session and Redis context immediately.
