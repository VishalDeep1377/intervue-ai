# Database Design

**Product:** AI Interview Preparation & Coaching Platform  
**Version:** 0.1  
**Status:** Logical data model proposal

> This is a logical schema, not executable migrations. Choose the database engine only after confirming the existing codebase and transaction/query requirements. The model favors strong ownership, traceability and auditable billing.

---

## 1. Design Goals

- Securely isolate candidate-owned records.
- Support onboarding, preparation plans, question bank, practice and feedback.
- Preserve prompt, model and rubric versions for AI evaluation traceability.
- Make payment and credit history auditable.
- Support account deletion and retention policies.
- Avoid storing raw audio or screen recordings in the MVP.

## 2. Entity Relationship Overview

```mermaid
erDiagram
    USER ||--o| CANDIDATE_PROFILE : has
    USER ||--o{ TARGET_ROLE : selects
    USER ||--o{ PREPARATION_PLAN : owns
    PREPARATION_PLAN ||--o{ PLAN_ITEM : contains
    USER ||--o{ PRACTICE_SESSION : starts
    PRACTICE_SESSION ||--o{ RESPONSE : contains
    QUESTION ||--o{ RESPONSE : answers
    QUESTION }o--o{ RUBRIC : evaluated_by
    PRACTICE_SESSION ||--o| FEEDBACK_REPORT : produces
    RESPONSE ||--o{ FEEDBACK_REPORT : informs
    USER ||--o{ CREDIT_LEDGER_ENTRY : owns
    USER ||--o{ PAYMENT : makes
    PAYMENT ||--o{ CREDIT_LEDGER_ENTRY : funds
    USER ||--o{ CONSENT_RECORD : grants
    USER ||--o{ AUDIT_EVENT : triggers
```

The diagram is conceptual. A production schema may introduce join tables for many-to-many relations and separate report-item tables.

## 3. Common Conventions

- Primary keys: UUID or another non-guessable identifier.
- Timestamps: UTC, stored consistently.
- User-owned tables: include `user_id` and enforce ownership in service logic.
- Money: store integer minor units (e.g. paise) plus ISO currency code; do not use floating-point money.
- Status fields: constrained enums or validated values.
- Soft deletion: use only where a documented recovery/audit need exists; do not let soft deletion contradict a user's deletion rights.
- JSON fields: reserve for flexible, versioned payloads; keep frequently queried fields relational.
- Secrets: never store plaintext credentials or provider secrets in application tables.

## 4. Core Entities

### 4.1 `users`

| Field | Type (logical) | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `email` | string | Required; normalized; unique. |
| `auth_provider` | string | Provider identifier; no access token stored here. |
| `auth_subject` | string | Provider-side subject; unique with provider. |
| `role` | enum | `candidate`, `admin`, `mentor` (mentor may be deferred). |
| `status` | enum | `active`, `pending_verification`, `suspended`, `deletion_pending`, `deleted`. |
| `email_verified_at` | timestamp nullable | Set after verification. |
| `created_at` | timestamp | Required. |
| `updated_at` | timestamp | Required. |
| `deleted_at` | timestamp nullable | Use only as part of documented deletion workflow. |

Constraints:
- Unique normalized email.
- Unique `(auth_provider, auth_subject)` where applicable.
- Admin role assignment must be restricted and audited.

### 4.2 `candidate_profiles`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | FK to `users`; unique for one-to-one profile. |
| `display_name` | string | Optional or required by UX decision. |
| `experience_level` | enum/string | Controlled values; define before launch. |
| `preferred_language` | string | Default may be English; user-editable. |
| `skills` | JSON or normalized relation | Validate and avoid arbitrary unbounded payloads. |
| `preparation_preferences` | JSON | Versioned shape. |
| `created_at`, `updated_at` | timestamp | Required. |

### 4.3 `target_roles`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | Owner FK. |
| `role_title` | string | Required. |
| `seniority` | string/enum | Optional. |
| `domain` | string | Optional. |
| `target_interview_date` | date nullable | Optional. |
| `is_primary` | boolean | At most one primary role per user. |
| `created_at`, `updated_at` | timestamp | Required. |

### 4.4 `preparation_plans`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | Owner FK. |
| `target_role_id` | UUID | FK to target role. |
| `title` | string | Required. |
| `status` | enum | `draft`, `active`, `completed`, `archived`. |
| `plan_version` | integer/string | Required for plan evolution. |
| `generation_metadata` | JSON | Model/prompt metadata, no unnecessary raw private content. |
| `created_at`, `updated_at` | timestamp | Required. |

### 4.5 `plan_items`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `plan_id` | UUID | FK to preparation plan. |
| `title` | string | Required. |
| `description` | text | Optional. |
| `activity_type` | enum | e.g. `read`, `practice_question`, `mock_interview`, `review`. |
| `topic` | string | Required or derived from content taxonomy. |
| `priority` | enum/int | Controlled range. |
| `status` | enum | `pending`, `in_progress`, `completed`, `skipped`. |
| `due_at` | timestamp nullable | Optional. |
| `sort_order` | integer | Required. |
| `created_at`, `updated_at` | timestamp | Required. |

### 4.6 `questions`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `slug` | string | Unique stable identifier. |
| `title` | string | Required. |
| `prompt` | text | Required. |
| `category` | enum/string | `behavioral`, `technical`, `system_design`, etc. |
| `topic` | string | Required. |
| `difficulty` | enum | Controlled scale, e.g. `beginner`, `intermediate`, `advanced`. |
| `role_tags` | JSON or join table | Validated tags. |
| `is_published` | boolean | Only published content visible to candidates. |
| `content_version` | integer | Increment when material changes. |
| `created_at`, `updated_at` | timestamp | Required. |

Recommended indexes:
- `(is_published, category, difficulty)`.
- Full-text/search index over title and prompt, if supported.
- Tag join indexes if normalized.

### 4.7 `rubrics` and `rubric_criteria`

`rubrics`:

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `name` | string | Required. |
| `category` | string | Required. |
| `version` | integer | Required; immutable after publication. |
| `scale_definition` | JSON | Explicit score/level semantics. |
| `is_active` | boolean | Only one active version per intended scope, unless version selection is explicit. |
| `created_at` | timestamp | Required. |

`rubric_criteria`:

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `rubric_id` | UUID | FK. |
| `key` | string | Stable criterion key. |
| `label` | string | Human-readable name. |
| `description` | text | Required. |
| `weight` | decimal/integer | Must follow documented scoring method. |
| `sort_order` | integer | Required. |

For STAR, criteria should explicitly represent Situation, Task, Action and Result, plus any approved cross-cutting dimensions such as clarity and specificity.

### 4.8 `practice_sessions`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | Owner FK. |
| `session_type` | enum | `star_practice`, `technical_practice`, `mock_interview`. |
| `target_role_id` | UUID nullable | Optional FK. |
| `status` | enum | `created`, `in_progress`, `paused`, `completed`, `abandoned`, `failed`. |
| `configuration` | JSON | Validated role/topic/difficulty/duration options. |
| `started_at` | timestamp nullable | Set when started. |
| `completed_at` | timestamp nullable | Set on completion. |
| `duration_seconds` | integer nullable | Derived/validated. |
| `created_at`, `updated_at` | timestamp | Required. |

### 4.9 `responses`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `session_id` | UUID | FK. |
| `user_id` | UUID | Owner FK; supports authorization and query efficiency. |
| `question_id` | UUID nullable | FK; nullable for generated follow-ups if modeled separately. |
| `sequence_number` | integer | Unique within session. |
| `response_text` | text | Candidate-authored content. |
| `response_metadata` | JSON | Limited, versioned metadata. |
| `submitted_at` | timestamp | Required. |
| `edited_at` | timestamp nullable | Optional. |

Avoid storing unnecessary duplicate transcript/audio content. If voice is added, define a separate transcript and media-retention model.

### 4.10 `feedback_reports`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | Owner FK. |
| `session_id` | UUID | FK. |
| `response_id` | UUID nullable | FK for response-level report. |
| `rubric_id` | UUID nullable | FK to exact rubric version. |
| `status` | enum | `pending`, `completed`, `failed`. |
| `summary` | text | Required when completed. |
| `strengths` | JSON | Structured evidence-linked items. |
| `improvements` | JSON | Structured actionable items. |
| `rubric_results` | JSON | Criterion key, level/score, rationale and evidence. |
| `next_steps` | JSON | Structured recommendations. |
| `uncertainties` | JSON | Missing context and limitations. |
| `ai_metadata` | JSON | Provider/model/prompt/schema versions and usage metadata. |
| `created_at`, `updated_at` | timestamp | Required. |

The report should reference evidence in the submitted response. Do not treat AI output as trusted or render raw HTML from it.

### 4.11 `payments`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | Owner FK. |
| `provider` | string | Payment provider key. |
| `provider_payment_id` | string nullable | Unique where provided. |
| `provider_order_id` | string nullable | Unique where provided. |
| `package_id` | UUID/string | Purchased package. |
| `amount_minor` | integer | Non-negative integer in minor currency units. |
| `currency` | string | ISO 4217 code. |
| `status` | enum | `created`, `pending`, `succeeded`, `failed`, `refunded`, `partially_refunded`. |
| `idempotency_key` | string | Unique for purchase creation where applicable. |
| `created_at`, `updated_at` | timestamp | Required. |

### 4.12 `credit_ledger_entries`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | Owner FK. |
| `payment_id` | UUID nullable | Related payment if purchased. |
| `entry_type` | enum | `grant`, `purchase`, `debit`, `refund`, `adjustment`, `expiry`. |
| `units_delta` | integer | Signed integer; never update historical entries. |
| `reference_type` | string nullable | e.g. session, payment, admin adjustment. |
| `reference_id` | UUID/string nullable | Related object. |
| `idempotency_key` | string nullable | Unique for event processing. |
| `description` | string | Human-readable explanation. |
| `created_at` | timestamp | Required. |

Available balance is derived from valid ledger entries, or maintained as a cache that can be reconciled against the ledger. Never rely only on a client-provided balance.

### 4.13 `consent_records` (future audio/screen and policy acceptance)

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID | Owner FK. |
| `feature` | enum/string | `microphone`, `screen_capture`, `policy_acceptance`, etc. |
| `purpose` | string | Required. |
| `policy_version` | string | Required. |
| `granted_at` | timestamp nullable | Null if not granted. |
| `withdrawn_at` | timestamp nullable | Set when withdrawn/stopped, where relevant. |
| `session_id` | UUID nullable | Related practice session. |
| `metadata` | JSON | Minimal technical metadata. |

Consent must be meaningful and revocable. A record does not replace the UI permission prompt or legal review.

### 4.14 `audit_events`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `actor_user_id` | UUID nullable | User or admin actor. |
| `event_type` | string | Controlled event name. |
| `resource_type` | string | Resource category. |
| `resource_id` | UUID/string nullable | Related resource. |
| `correlation_id` | string nullable | Request trace. |
| `metadata` | JSON | Redacted; no secrets or raw answer text. |
| `created_at` | timestamp | Required. |

### 4.15 `support_requests`

| Field | Type | Rules |
|---|---|---|
| `id` | UUID | Primary key. |
| `user_id` | UUID nullable | Nullable for pre-login support. |
| `category` | string | Required. |
| `subject` | string | Required. |
| `message` | text | Validate length and sanitize. |
| `status` | enum | `open`, `in_progress`, `resolved`, `closed`. |
| `created_at`, `updated_at` | timestamp | Required. |

## 5. Relationship and Integrity Rules

- A user owns their profile, target roles, plans, practice sessions, responses, reports, payments and credit ledger entries.
- A plan item must belong to a plan owned by the same user as the plan.
- A response must belong to a session owned by the same user.
- A feedback report must reference a session and, when applicable, a response within that same session.
- Published questions and rubric versions should not be destructively edited after use; publish a new version.
- Payment webhook processing must be idempotent.
- Ledger entries are immutable; refunds and corrections use compensating entries.
- Deleting a user must trigger the approved retention/anonymization/deletion workflow across dependent records and storage.

## 6. Indexing Recommendations

At minimum, evaluate:

- `users(email_normalized)` unique.
- `candidate_profiles(user_id)` unique.
- `target_roles(user_id, is_primary)`.
- `preparation_plans(user_id, status, updated_at)`.
- `plan_items(plan_id, status, sort_order)`.
- `questions(is_published, category, difficulty)`.
- `practice_sessions(user_id, created_at)`.
- `responses(session_id, sequence_number)` unique.
- `feedback_reports(user_id, created_at)`.
- `payments(user_id, created_at)`.
- `payments(provider, provider_payment_id)` unique where non-null.
- `credit_ledger_entries(user_id, created_at)`.
- `credit_ledger_entries(idempotency_key)` unique where non-null.
- `audit_events(created_at, event_type)`.

Tune indexes using actual query plans and production-like data; do not add indexes without measuring their write and storage cost.

## 7. Data Retention and Deletion

Before launch, define retention for:

| Data | Default design direction | Policy decision required |
|---|---|---|
| Account/profile | Retain while account is active. | Deletion and legal retention exceptions. |
| Candidate answers | Retain for practice history while account is active. | User deletion and export rules. |
| AI feedback reports | Retain with linked session. | Retention duration and model-evaluation use. |
| Payment records | Retain as required for accounting/legal obligations. | Jurisdiction-specific retention. |
| Raw audio | Do not retain by default. | If retained, purpose, consent and short retention period. |
| Screen captures | Do not collect in MVP. | Future explicit retention policy. |
| Logs/audit events | Redacted and access-controlled. | Retention schedule and compliance requirements. |

## 8. Migration and Seed Data Strategy

- Use version-controlled migrations.
- Apply migrations in staging before production.
- Keep seed question content separate from user-generated data.
- Seed only original or properly licensed interview questions and rubrics.
- Include migration rollback or forward-fix instructions.
- Never seed fake testimonials, fake user accounts presented as real, or fabricated verification records.

## 9. Open Database Decisions

- Database engine and hosting.
- UUID implementation and ID generation.
- Full-text search approach.
- Whether skills/tags need normalized join tables.
- Exact credit unit semantics and expiry behavior.
- Data deletion/anonymization rules for financial records.
- Whether voice transcripts need a separate table in P1.
- Whether mentor and admin domains are in the first release.
