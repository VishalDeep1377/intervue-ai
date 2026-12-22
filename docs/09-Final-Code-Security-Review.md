# INTERVUE AI — Phase 8.2 Final Code-Side Security Review

**Date:** 2026-12-22  
**Scope:** Distributed Next.js rate limiting, explicit Origin/CSRF validation, Razorpay transaction atomicity audit, and full regression suite

---

## 1. Files Inspected & Modified

- **Inspected:**
  - [lib/rate-limit.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/lib/rate-limit.ts), [app/api/ai/feedback/route.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/app/api/ai/feedback/route.ts), [app/api/plans/generate/route.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/app/api/plans/generate/route.ts), [app/api/billing/checkout/route.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/app/api/billing/checkout/route.ts)
  - [app/api/billing/webhook/route.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/app/api/billing/webhook/route.ts) & [0002_security_and_billing_hardening.sql](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/supabase/migrations/0002_security_and_billing_hardening.sql)
- **Created / Modified:**
  - [lib/rate-limit.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/lib/rate-limit.ts) — Replaced process-local `Map` with atomic Upstash Redis REST pipeline (`INCR` + `PEXPIRE ... NX` + `PTTL` with 1.5s timeout), failing closed (`503 RATE_LIMITER_UNAVAILABLE`) in production when Redis REST is missing or unreachable, with explicit non-production local fallback.
  - [lib/security/origin.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/lib/security/origin.ts) — Explicit Origin/Referer CSRF validation against `ALLOWED_ORIGINS` and `NEXT_PUBLIC_APP_URL` (never trusting `X-Forwarded-Host`), rejecting untrusted/malformed origins (`403 FORBIDDEN_ORIGIN`) and missing Origin+Referer in production (`403 ORIGIN_REQUIRED`).
  - [lib/security/route-guard.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/lib/security/route-guard.ts) — Shared `checkOriginGuard` and `checkRateLimitGuard` helpers.
  - [app/api/ai/feedback/route.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/app/api/ai/feedback/route.ts), [app/api/plans/generate/route.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/app/api/plans/generate/route.ts), [app/api/billing/checkout/route.ts](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/app/api/billing/checkout/route.ts) — Wired Origin validation and distributed rate limiting into all cookie-authenticated state-changing Next.js routes.
  - [.env.example](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/.env.example) — Documented `ALLOWED_ORIGINS`, `UPSTASH_REDIS_REST_URL`, and `UPSTASH_REDIS_REST_TOKEN`.
  - [tests/security-hardening.test.mjs](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/tests/security-hardening.test.mjs) & [tests/webhook-security.test.mjs](file:///c:/Users/Vishal%20Deep/Desktop/LPU/INTERVUE_AI/tests/webhook-security.test.mjs) — Added Origin, distributed rate-limit concurrency/fail-closed, and webhook currency/amount tests.

---

## 2. Security Findings & Resolution

| Severity | Finding | Resolution |
|---|---|---|
| **High** | Next.js `lib/rate-limit.ts` used a process-local `Map` and `/api/billing/checkout` lacked rate limiting | Replaced with distributed Upstash Redis REST pipeline (`fail_closed` in production) and applied to all 3 state-changing Next.js routes. |
| **Medium** | Cookie-authenticated Next.js `POST` routes lacked explicit `Origin` CSRF validation | Added `validateTrustedOrigin` (`403 FORBIDDEN_ORIGIN` / `403 ORIGIN_REQUIRED`) across `/api/ai/feedback`, `/api/plans/generate`, and `/api/billing/checkout`. |
| **Verified OK** | Razorpay webhook & SQL RPC atomicity | Inspected `fulfill_razorpay_payment`: raw-body HMAC-SHA256 verified before JSON parse; `amount`, `currency`, and `status === "captured"` validated against `BILLING_PACKAGES`; `billing_webhook_events` (`UNIQUE (provider, provider_event_id)` + `ON CONFLICT DO NOTHING`), `payments`, and `credit_ledger_entries` execute inside one atomic PostgreSQL PL/pgSQL transaction. |

---

## 3. Exact Tests Executed & Results

| Suite / Command | Mode | Result |
|---|---|---|
| `backend\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v` | Mocked Redis & mocked STT/LLM | **PASS — 36/36 tests** |
| `node --test tests/webhook-security.test.mjs tests/security-hardening.test.mjs` | Mocked Upstash REST fetch & Node `node:test` | **PASS — 3/3 tests** |
| `npm run typecheck` | TypeScript strict | **PASS — 0 errors** |
| `Remove-Item -Recurse -Force .next; npm run build` | Next.js production build | **PASS — 22 routes built** |
| `backend\.venv\Scripts\python.exe backend\tests\e2e_browser.py` | Chrome & Edge (mocked STT/LLM) | **PASS — 2/2 browsers** |

---

## 4. Tests Blocked by Unavailable Infrastructure
- **Live PostgreSQL / Supabase Concurrency Test:** Concurrent duplicate Razorpay webhook fulfillment against `fulfill_razorpay_payment` in a live Postgres database is **BLOCKED** (Supabase credentials unset).
- **Live Upstash Redis REST & FastAPI Redis:** **BLOCKED** (`UPSTASH_REDIS_REST_URL` and `REDIS_URL` unset).
- **Docker Build & Live STT/LLM:** **BLOCKED** (`docker` CLI not installed; provider keys unset).

---

## 5. Remaining Risks & Conclusion
- All **code-side security hardening** (distributed Next.js + FastAPI rate limiting, fail-closed production guards, explicit Origin CSRF validation, single-use WS tickets with log redaction, and atomic payment RPC design) is **complete**.
- **Production readiness** remains gated on executing the live staging infrastructure checks (Docker, Redis, Supabase migrations/RLS, Upstash REST, and live Deepgram/OpenAI/Gemini verification).
