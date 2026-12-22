# Implementation notes and traceability

## Source documents used
- `01-PRD`: supplied `AI_Interview_Coach_PRD_v1.docx` (version 0.1, draft).
- `02-SRS`: `02_Software_Requirements_Specification.md`.
- `03-Architecture`: `03_Technical_Architecture.md`.
- `04-Database`: `04_Database_Design.md`.
- `05-API`: `05_API_Specification.md`.

## Requirement mapping

| PRD area | Implemented starter surface | Status |
|---|---|---|
| Marketing landing page | `/` | Implemented |
| Authentication | `/login`, `/signup`, Supabase helpers and middleware | Supabase connection pending credentials |
| Role onboarding and plan | `/onboarding`, `/api/plans/generate` | Demo generator; persistence pending |
| Question bank | `/questions`, `lib/questions.ts`, SQL seed | Local sample content + database seed |
| STAR coach | `/practice/star`, `/api/ai/feedback` | Demo heuristic + optional provider adapter; Supabase persistence when configured |
| Text mock interview | `/mock-interview` | Local browser-state simulation; persistence/report integration pending |
| Dashboard and progress | `/dashboard`, `/progress` | UI foundation; real analytics persistence pending |
| Billing and credits | `/billing`, checkout route, webhook signature check | Checkout requires credentials; webhook ledger fulfillment intentionally pending |
| Admin | `/admin`, allowlist middleware | Access gate only; CRUD pending |
| Speech transcription | Not shipped | P1 |
| Screen-aware practice | Not shipped | P2 |
| Resume upload and mentor booking | Not shipped | P1 / validate |

## Important gaps before production

1. Persist onboarding, plans, sessions and reports through Supabase server routes.
2. Implement transactional, idempotent payment webhook fulfillment and credit ledger writes (prefer a Postgres function/RPC).
3. Add password reset, email verification UX and session logout.
4. Add CRUD/admin audit logging and support workflows.
5. Add automated tests (unit, integration, e2e, RLS, payment replay and AI evaluation).
6. Finalize policy/legal copy and retention rules.
7. Define pricing/credit semantics and replace sample values only after product-owner approval.
8. Add rate limiting, CAPTCHA/abuse controls, monitoring, backups and restore drills.
9. Add account export/deletion orchestration and ensure financial records follow applicable retention obligations.
10. Run dependency/security review and production deployment review.
