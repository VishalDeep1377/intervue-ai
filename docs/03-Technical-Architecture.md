# Technical Architecture

**Product:** AI Interview Preparation & Coaching Platform  
**Version:** 0.1  
**Status:** Proposed logical architecture — technology decisions pending

> This document describes the target architecture implied by the PRD. It does not assume an existing codebase, selected cloud provider or confirmed vendor. Validate choices against the actual repository, deployment constraints, budget and team skills before implementation.

---

## 1. Architecture Goals

1. Deliver a focused web MVP with a dependable candidate preparation loop.
2. Keep authentication, authorization, billing and usage enforcement server-side.
3. Isolate AI providers behind an orchestration/service boundary.
4. Make AI outputs structured, validated, versioned and measurable.
5. Protect candidate responses, transcripts, uploaded files and payment records.
6. Add speech and screen-aware practice later without coupling them to the MVP.
7. Control model cost and support provider changes without rewriting product logic.

## 2. MVP System Context

```mermaid
flowchart LR
    C[Candidate] --> WEB[Responsive Web App]
    A[Administrator] --> WEB
    WEB --> API[Backend API]
    API --> AUTH[Authentication]
    API --> DB[(Application Database)]
    API --> AI[AI Orchestration]
    AI --> LLM[LLM Provider]
    API --> PAY[Payment Adapter]
    PAY --> PG[Payment Gateway]
    PG --> WH[Verified Webhook]
    WH --> API
    API --> OBS[Logs / Metrics / Traces]
```

### Trust boundaries

- Browser to backend: untrusted client input; validate and authorize every request.
- Backend to AI provider: send only task-relevant context; avoid unnecessary personal data.
- Payment gateway to webhook endpoint: verify signatures and process idempotently.
- Admin interface to backend: require explicit admin role and audit sensitive changes.

## 3. Logical Components

| Component | Responsibility | MVP status |
|---|---|---|
| Web client | Onboarding, dashboard, question bank, STAR practice, text mock interview, reports and billing UI. | P0 |
| Identity service | Registration, login, session lifecycle and account recovery. | P0 |
| Profile service | Candidate profile, target role and preferences. | P0 |
| Preparation service | Generate and maintain preparation plans and plan items. | P0 |
| Content service | Questions, categories, tags and rubric versions. | P0 |
| Practice service | Session lifecycle, responses and attempt history. | P0 |
| AI orchestration service | Prompt selection, context assembly, provider routing, schema validation and cost logging. | P0 |
| Feedback service | Persist structured reports and recommendations. | P0 |
| Progress service | Aggregate activity and comparable rubric trends. | P0 |
| Billing service | Checkout, payment state, credit ledger and usage enforcement. | P0 |
| Admin service | Question, rubric, pricing and support administration. | P0 |
| Speech adapter | Consent-based speech-to-text and optional text-to-speech. | P1 |
| Screen analysis adapter | User-selected screen/window analysis in authorized practice. | P2 |

## 4. Recommended Deployment Shape

For the first release, prefer a **modular monolith** over premature microservices:

- One deployable backend with clearly separated domain modules.
- One application database with explicit ownership and access rules.
- A background job mechanism for slower AI/report generation if synchronous execution is unreliable.
- A separate object-storage bucket/container only if user uploads are introduced.
- Provider adapters for AI, payments and speech.

This reduces operational overhead while preserving boundaries that can later be extracted if scale requires it.

## 5. Request and Data Flows

### 5.1 Onboarding and preparation plan

```mermaid
sequenceDiagram
    actor User
    participant Web
    participant API
    participant Profile
    participant Planner
    participant AI
    participant DB

    User->>Web: Submit onboarding
    Web->>API: POST onboarding data
    API->>API: Authenticate and validate
    API->>Profile: Save profile and target role
    Profile->>DB: Persist profile
    API->>Planner: Request preparation plan
    Planner->>AI: Generate structured plan
    AI-->>Planner: Proposed plan JSON
    Planner->>Planner: Validate schema and constraints
    Planner->>DB: Save plan and plan items
    API-->>Web: Return plan summary
    Web-->>User: Show next recommended action
```

If the AI response fails validation, do not persist malformed plan data. Return a recoverable error or a deterministic baseline plan approved by product.

### 5.2 STAR feedback

1. Candidate submits a text answer.
2. Backend verifies session ownership and question/rubric version.
3. Backend assembles only relevant context.
4. AI provider returns structured assessment.
5. Backend validates schema, evidence references and output limits.
6. Feedback report is stored with model and prompt version.
7. Candidate sees strengths, gaps and suggested revisions.

The model must not invent candidate achievements. If the answer lacks evidence, the feedback should ask for it rather than fabricate it.

### 5.3 Text mock interview

1. Candidate configures role, topic, difficulty and duration.
2. Practice service creates a session.
3. Interview flow selects an eligible question.
4. Candidate response is saved.
5. Follow-up generation is invoked only when appropriate.
6. On completion, the feedback pipeline evaluates the session.
7. Report and progress aggregates are updated.

### 5.4 Purchase and credit fulfillment

```mermaid
sequenceDiagram
    actor User
    participant Web
    participant API
    participant Billing
    participant Gateway
    participant DB

    User->>Web: Confirm package
    Web->>API: Create checkout
    API->>Billing: Validate package and price
    Billing->>Gateway: Create checkout session
    Gateway-->>Web: Hosted checkout URL
    Web-->>User: Redirect to gateway
    Gateway->>API: Payment webhook
    API->>API: Verify signature
    API->>Billing: Process event idempotently
    Billing->>DB: Save payment and ledger entry
    Web->>API: Refresh balance
    API-->>Web: Confirm updated balance
```

Never grant credits solely because the browser redirects to a success URL. The verified payment event is authoritative.

## 6. AI Orchestration Design

### 6.1 Task types

- `PREPARATION_PLAN`
- `STAR_FEEDBACK`
- `MOCK_QUESTION`
- `FOLLOW_UP_QUESTION`
- `MOCK_INTERVIEW_REPORT`
- `PROGRESS_RECOMMENDATION`

### 6.2 Provider abstraction

Define an internal interface conceptually similar to:

```text
AIProvider.generate(
  taskType,
  messagesOrInput,
  outputSchema,
  modelConfiguration,
  timeout
) -> ProviderResult
```

The exact language and interface are implementation decisions. Business modules should not depend directly on a specific vendor SDK.

### 6.3 Prompt and model versioning

Persist or log, where appropriate:

- task type;
- prompt template identifier and version;
- model/provider identifier;
- schema version;
- request correlation ID;
- token/usage metadata and estimated cost;
- latency and outcome;
- validation result.

Do not log full private candidate responses by default. Use redacted diagnostics and restricted access for evaluation workflows.

### 6.4 Structured output validation

- Validate required fields, types, enum values and maximum lengths.
- Reject or safely retry malformed outputs.
- Verify evidence references against the submitted response.
- Treat model output as untrusted data; sanitize before rendering.
- Store the rubric version used for evaluation.
- Keep raw provider output only if justified by a documented retention purpose.

### 6.5 AI quality controls

- Human-reviewed evaluation dataset for each task type.
- Regression tests after model, prompt or rubric changes.
- Factuality checks for unsupported candidate facts.
- Explicit uncertainty when context is insufficient.
- Feedback report should not estimate hiring probability.

## 7. Data Architecture

Use a relational model as the default for transactional entities such as users, sessions, payments and credit ledger entries. A document-oriented store may also be viable, but the final choice must be based on query patterns, transaction requirements and the team's current stack.

Key design principles:

- Every candidate-owned record has an owner identifier.
- Ownership checks are enforced in backend services and, where available, database policies.
- Payment and credit ledger records are append-only; corrections use compensating entries.
- Questions and rubrics are versioned.
- AI reports reference the exact session, response and rubric version.
- Deletion and retention behavior is designed before storing audio or uploaded files.

See `04_Database_Design.md`.

## 8. API Architecture

- Version public APIs, e.g. `/api/v1`.
- Use a consistent JSON response envelope.
- Validate request bodies and query parameters.
- Enforce authentication and authorization in middleware and domain services.
- Use pagination for lists.
- Use idempotency keys for payment/credit-affecting operations.
- Use correlation IDs across API, AI and payment events.
- Keep provider credentials server-side.

See `05_API_Specification.md`.

## 9. Security Architecture

### Authentication and authorization

- Use a proven authentication library/provider rather than custom password cryptography.
- Secure cookies or equivalent session storage.
- Verify authorization for every object identifier received from the client.
- Apply role-based access for admin operations.
- Add rate limits for sign-in, recovery and AI generation.

### Secrets and configuration

- Store secrets in the deployment platform's secret manager or equivalent.
- Never commit `.env` files containing real credentials.
- Separate development, staging and production credentials.
- Rotate credentials after suspected exposure.

### Data protection

- TLS for all external network traffic.
- Encryption at rest for sensitive persisted data.
- Minimize data sent to AI providers.
- Use private object storage and short-lived signed URLs for uploads.
- Define retention and deletion schedules.
- Avoid storing raw audio by default; if stored, require explicit purpose, consent and retention rules.

### Billing

- Verify webhook signatures.
- Use provider event IDs for idempotency.
- Maintain an immutable credit ledger.
- Reconcile payment and credit records.
- Do not store card data.

### Audit

Record security-relevant events such as admin changes, payment state changes, account deletion requests and consent changes. Avoid placing raw interview answers or secrets in audit logs.

## 10. Privacy and Consent Architecture

For future audio/screen capabilities:

1. Request permission only at the point of use.
2. Explain what data is captured and why.
3. Require explicit session consent.
4. Display a persistent recording/sharing indicator.
5. Provide an immediate stop control.
6. Capture only the selected input/window.
7. Allow review and deletion according to policy.
8. Do not use capture to hide AI assistance in a real hiring assessment or evade monitoring.

Consent records should include the feature, purpose, policy version, timestamp and withdrawal/stop state where appropriate.

## 11. Observability and Operations

Track:

- API request rate, latency and error rate.
- AI task latency, failure rate, schema rejection rate and cost.
- Practice session start/completion/failure.
- Payment webhook verification and fulfillment.
- Credit ledger reconciliation failures.
- Authentication abuse and authorization denials.
- Background job backlog and retry exhaustion.

Operational requirements:

- Structured logs with correlation IDs.
- Alerts for payment fulfillment failures and elevated provider errors.
- Backups and tested restore procedure.
- Incident response owner and escalation path.
- Rollback procedure for each production release.

## 12. Performance and Reliability Strategy

Do not set public numerical claims before measurement. During private beta:

- Establish p50 and p95 response times by endpoint and AI task.
- Set timeout budgets for each provider call.
- Use bounded retries with backoff for transient failures.
- Avoid retrying non-idempotent payment operations without an idempotency strategy.
- Save practice responses incrementally.
- Use asynchronous processing for reports when response time is unpredictable.
- Provide a clear state when report generation is still processing.

## 13. Testing Strategy

| Layer | Test focus |
|---|---|
| Unit | Validation, ownership rules, state transitions, credit calculations, rubric mapping. |
| Integration | Database transactions, AI adapters, payment webhooks and background jobs. |
| End-to-end | Onboarding → plan → practice → report → progress → purchase. |
| Security | Cross-user access, privilege escalation, injection, rate limits and webhook spoofing. |
| AI evaluation | Factuality, evidence linkage, rubric consistency, unsupported claims and regression. |
| Accessibility | Keyboard flow, labels, contrast, responsive behavior and screen-reader semantics. |
| Resilience | Provider timeout, malformed output, duplicate webhook, database interruption and retry exhaustion. |

## 14. Architecture Decision Records (ADRs) — Pending

The following decisions must be recorded before implementation:

| ADR | Decision | Status |
|---|---|---|
| ADR-001 | Frontend framework and deployment platform | TBD |
| ADR-002 | Backend framework and modular structure | TBD |
| ADR-003 | Relational vs document database | TBD |
| ADR-004 | Authentication provider and session model | TBD |
| ADR-005 | AI model provider and fallback strategy | TBD |
| ADR-006 | Payment gateway and credit validity | TBD |
| ADR-007 | Background jobs / queue mechanism | TBD |
| ADR-008 | File storage and retention | TBD |
| ADR-009 | Speech provider for P1 | Deferred |
| ADR-010 | Desktop/screen-aware approach for P2 | Deferred |

## 15. Recommended Implementation Sequence

1. Repository and deployment audit; confirm stack and constraints.
2. Domain model, auth and authorization foundation.
3. Profile, onboarding and target-role model.
4. Question bank and rubric versioning.
5. Practice session lifecycle.
6. AI orchestration and schema validation.
7. STAR feedback and text mock interview.
8. Reports, progress and dashboard.
9. Credit ledger, payment integration and admin controls.
10. Security, privacy, AI evaluation and launch readiness.

## 16. Architecture Exit Criteria

- Module boundaries and ownership rules are documented.
- AI provider is isolated behind an adapter.
- Prompt, model and rubric versions are traceable.
- Payment fulfillment is verified and idempotent.
- User data is isolated and deletion behavior is understood.
- Monitoring, backups and rollback are tested.
- No P2 screen-capture feature is introduced into MVP by accident.
