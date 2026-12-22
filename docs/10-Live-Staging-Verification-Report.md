# INTERVUE AI — Phase 8.3 Staging Setup & Live Verification Report

**Timestamp:** 2026-12-22T23:11:20+05:30  
**Status Legend:** `PASS` · `FAIL` · `BLOCKED` · `NOT TESTED`  
*(Mocked tests are never reported as live tests.)*

---

## 1. Recommended Staging Hosting Architecture

The existing configuration supports deploying cleanly to standard managed platforms without code changes:

| Service | Recommended Hosting Options | Notes |
|---|---|---|
| **Next.js 15 Frontend** | **Vercel** (or Railway / Render Node 22) | Uses `NEXT_PUBLIC_APP_URL`, `ALLOWED_ORIGINS`, `UPSTASH_REDIS_REST_*`. |
| **FastAPI Docker Backend** | **Railway** / **Render** / **Fly.io** / **AWS ECS** | Uses `backend/Dockerfile` (non-root `appuser`, `/health/live`, `/health/ready`, WSS behind TLS proxy). |
| **Redis (FastAPI + Next.js)** | **Upstash Redis** (single database) | Provides both `rediss://...` (`REDIS_URL` with TLS) for FastAPI and `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` for Next.js. |
| **Auth & Database** | **Supabase** (dedicated staging project) | Apply `0001_initial_schema.sql` and `0002_security_and_billing_hardening.sql`. |
| **AI & STT** | **Deepgram** (`nova-3`), **OpenAI** (`gpt-4.1-mini`), **Gemini** (`2.5-flash`) | Server-side API keys only. |
| **Billing (Optional)** | **Razorpay Test Mode** | Keep `PAYMENTS_ENABLED=false` until staging webhook tests pass. |

### Deployment Readiness Check (Audited)
- **Redis TLS (`rediss://`):** Supported natively by `redis.Redis.from_url(settings.redis_url)` in `backend/app/services/redis_store.py`.
- **HTTPS / WSS & CORS:** FastAPI enforces `CORS_ORIGINS` (rejects `localhost` in `ENVIRONMENT=production`) and `TRUSTED_PROXY_IPS`; Next.js enforces `ALLOWED_ORIGINS` + `NEXT_PUBLIC_APP_URL`.
- **Health & Graceful Shutdown:** `/health/live`, `/health/ready`, `SIGTERM` graceful shutdown (`--timeout-graceful-shutdown 20`), and `lifespan` client cleanup are configured.

---

## 2. Staging Environment Setup Guide (Action Required Before Live Run)

1. **Supabase Staging Project:**
   - Create a staging project in Supabase.
   - Run `supabase/migrations/0001_initial_schema.sql` and `supabase/migrations/0002_security_and_billing_hardening.sql` in the SQL Editor.
   - Add staging Auth redirect URL: `https://<staging-frontend-domain>/auth/callback`.
   - Copy `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (Next.js server-only), and `SUPABASE_JWT_SECRET` (FastAPI).
2. **Upstash Redis (Staging):**
   - Create one Upstash Redis database (TLS enabled).
   - Set `REDIS_URL=rediss://...` on FastAPI and `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` on Next.js.
3. **AI & STT Keys:**
   - Provision `DEEPGRAM_API_KEY`, `AI_API_KEY` (OpenAI), and `GEMINI_API_KEY` (Google AI Studio / Vertex).
4. **Razorpay Test Mode (if testing billing):**
   - Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `PAYMENTS_ENABLED=true`, `PAYMENTS_FULFILLMENT_READY=true`.
   - Configure Razorpay Test Webhook URL: `https://<staging-frontend-domain>/api/billing/webhook` for `payment.captured`.
5. **Run Live Smoke Verification:**
   ```bash
   backend\.venv\Scripts\python.exe backend\tests\live_staging_smoke.py
   ```

---

## 3. Live Staging Verification Results

| Area | Check | Status | Details / Reason |
|---|---|---|---|
| **Docker & FastAPI** | `docker build` & non-root runtime | **BLOCKED** | `docker` CLI is not installed on this Windows host. |
| **Docker & FastAPI** | Container `/health/live`, `/health/ready`, `SIGTERM` | **BLOCKED** | Requires Docker runtime. |
| **Redis (FastAPI)** | Multi-worker session sharing, TTL, fail-closed | **BLOCKED** | No Redis server / `REDIS_URL` provisioned yet. |
| **Upstash (Next.js)** | Real REST connectivity, atomic `INCR`, TTL | **BLOCKED** | `UPSTASH_REDIS_REST_URL` & `TOKEN` not provisioned yet. |
| **Supabase** | Migrations `0001` & `0002`, two-user RLS, RPC perms | **BLOCKED** | Staging Supabase project credentials `<EMPTY>`. |
| **WebSocket (Live)** | Real WSS ticket flow & reconnect over TLS | **NOT TESTED** | Requires deployed staging FastAPI + TLS proxy. |
| **Deepgram** | Live Nova-3 transcription & real latency | **NOT TESTED** | `DEEPGRAM_API_KEY` not configured. |
| **OpenAI & Gemini** | Live `gpt-4.1-mini` TTFT & `gemini-2.5-flash` fallback | **NOT TESTED** | `AI_API_KEY` and `GEMINI_API_KEY` not configured. |
| **Razorpay (Test Mode)** | Live test webhook & Postgres `fulfill_razorpay_payment` | **NOT TESTED** | Razorpay test keys & Supabase staging DB not configured. |
| **Logs & Privacy** | Staging log inspection (no tickets/audio/secrets) | **NOT TESTED** | Awaits live staging deployment. |

---

## 4. Remaining Manual Actions Required From You
1. Create staging accounts/projects for **Supabase**, **Upstash Redis**, **Deepgram**, **OpenAI**, **Google Gemini**, and (optionally) **Razorpay Test Mode** — no paid resources were created automatically.
2. Deploy `backend/Dockerfile` to your chosen container host and Next.js to your frontend host with `ENVIRONMENT=production`, `NEXT_PUBLIC_DEMO_MODE=false`, and HTTPS/WSS URLs.
3. Run `backend/tests/live_staging_smoke.py` and complete the live checks in `docs/07-Production-Deployment-and-Staging-Checklist.md` to record real p50/p95 latencies.
