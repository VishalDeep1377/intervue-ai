# API Specification

**Product:** AI Interview Preparation & Coaching Platform  
**Version:** 0.1  
**Status:** Draft API contract — implementation and provider details pending

> This document defines proposed REST-style endpoints and payload contracts. It is not a claim that these routes already exist. Final authentication, framework, database and payment-provider choices remain open.

---

## 1. API Conventions

### 1.1 Base path

`/api/v1`

### 1.2 Content type

- Requests: `application/json`, except explicitly documented file uploads.
- Responses: `application/json`.

### 1.3 Authentication

- Protected routes require an authenticated session or bearer credential, depending on the selected auth implementation.
- The server derives the user identity from the verified session/token.
- Do not trust `userId` supplied by the client to establish ownership.
- Admin routes require an explicit admin role.

### 1.4 Response envelope

Success:

```json
{
  "data": {},
  "meta": {
    "requestId": "req_example"
  }
}
```

Error:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "One or more fields are invalid.",
    "details": [
      {
        "field": "targetRole",
        "reason": "Required"
      }
    ],
    "requestId": "req_example"
  }
}
```

Do not expose stack traces, provider secrets, internal prompts or sensitive records in errors.

### 1.5 Pagination

For collection endpoints, use cursor pagination where practical:

- Query: `limit`, `cursor`.
- Response metadata: `nextCursor`, `hasMore`.
- Enforce a server-side maximum page size.

### 1.6 Idempotency

Require an `Idempotency-Key` header for purchase creation and other operations that may create financial or usage side effects.

### 1.7 Common status codes

| Status | Meaning |
|---|---|
| 200 | Successful read or update. |
| 201 | Resource created. |
| 202 | Accepted for asynchronous processing. |
| 204 | Successful operation with no response body. |
| 400 | Malformed request. |
| 401 | Authentication required or expired. |
| 403 | Authenticated but not permitted. |
| 404 | Resource not found or not visible to caller. |
| 409 | State conflict or idempotency conflict. |
| 422 | Valid JSON but business validation failed. |
| 429 | Rate limit or usage limit reached. |
| 502/503 | Upstream provider unavailable or invalid response. |
| 500 | Unexpected server error. |

## 2. Authentication and Profile

Authentication endpoints may be implemented by a selected auth provider rather than custom API routes. The application still needs profile and onboarding contracts.

### `GET /users/me`

Returns the current authenticated user's safe profile summary.

Example:

```json
{
  "data": {
    "id": "usr_123",
    "email": "candidate@example.com",
    "role": "candidate",
    "status": "active"
  }
}
```

### `GET /profile`

Returns the current user's candidate profile.

### `PUT /profile`

Request:

```json
{
  "displayName": "Alex",
  "experienceLevel": "early_career",
  "preferredLanguage": "en",
  "skills": ["Python", "Data Structures"],
  "preparationPreferences": {
    "dailyMinutes": 45,
    "focusAreas": ["technical", "behavioral"]
  }
}
```

Validation:
- `experienceLevel` must be from the configured enum.
- `skills` has a maximum item count and item length.
- Unknown fields are rejected or ignored consistently; document the chosen behavior.

### `POST /onboarding`

Request:

```json
{
  "targetRole": {
    "title": "Software Engineer",
    "seniority": "entry_level",
    "domain": "technology",
    "interviewDate": null
  },
  "baseline": {
    "selfAssessedAreas": [
      {
        "topic": "data_structures",
        "level": "intermediate"
      }
    ]
  },
  "preferences": {
    "preferredLanguage": "en",
    "dailyMinutes": 45
  }
}
```

Response: created/updated profile, target role and preparation plan summary.

## 3. Preparation Plans

### `GET /plans/active`

Returns the active plan for the current user.

### `GET /plans`

Returns paginated plan history.

### `GET /plans/{planId}`

Returns a plan and its items after ownership authorization.

### `POST /plans/generate`

Request:

```json
{
  "targetRoleId": "role_123",
  "interviewDate": null,
  "focusAreas": ["data_structures", "behavioral"],
  "availableMinutesPerDay": 45
}
```

Response may be synchronous (`201`) or asynchronous (`202`) depending on the AI processing design. If asynchronous, return a job/resource identifier and expose a status endpoint.

### `PATCH /plans/{planId}/items/{itemId}`

Request:

```json
{
  "status": "completed"
}
```

Allowed transitions must be defined and enforced server-side.

## 4. Question Bank

### `GET /questions`

Query parameters:
- `category`
- `topic`
- `difficulty`
- `role`
- `search`
- `limit`
- `cursor`

Response:

```json
{
  "data": [
    {
      "id": "q_123",
      "slug": "explain-hash-maps",
      "title": "Explain hash maps",
      "category": "technical",
      "topic": "data_structures",
      "difficulty": "intermediate"
    }
  ],
  "meta": {
    "nextCursor": null,
    "hasMore": false
  }
}
```

### `GET /questions/{questionId}`

Returns question details and applicable rubric summary. Only published questions are visible to candidates.

## 5. STAR Practice

### `POST /practice/star`

Request:

```json
{
  "questionId": "q_behavioral_123",
  "answerText": "In my previous project, ..."
}
```

Response: create a practice session/response and either return a pending feedback resource or a completed feedback report.

### `POST /practice/sessions/{sessionId}/responses`

Request:

```json
{
  "questionId": "q_behavioral_123",
  "answerText": "Candidate-authored response text."
}
```

### `POST /practice/responses/{responseId}/feedback`

Request:

```json
{
  "feedbackType": "star",
  "rubricVersion": "star-v1"
}
```

Response:

```json
{
  "data": {
    "feedbackReportId": "fr_123",
    "status": "pending"
  }
}
```

### `GET /feedback-reports/{reportId}`

Returns a validated feedback report.

Example:

```json
{
  "data": {
    "id": "fr_123",
    "status": "completed",
    "summary": "Your answer communicates ownership but needs a clearer outcome.",
    "strengths": [
      {
        "observation": "You explained the action you personally took.",
        "evidence": "I redesigned the data import process..."
      }
    ],
    "improvements": [
      {
        "gap": "The result is not quantified.",
        "suggestion": "If you have a verified metric, add it. Do not invent a number."
      }
    ],
    "rubricResults": [
      {
        "criterion": "situation",
        "level": "present",
        "rationale": "The context is understandable.",
        "evidence": "In my previous project..."
      },
      {
        "criterion": "task",
        "level": "partial",
        "rationale": "Your responsibility could be stated more clearly.",
        "evidence": null
      }
    ],
    "nextSteps": [
      {
        "action": "Rewrite the Result section with a verifiable outcome.",
        "relatedTopic": "behavioral"
      }
    ],
    "uncertainties": [
      "No measurable outcome was included in the submitted answer."
    ]
  }
}
```

Do not return a hiring probability. The `evidence` field must refer to the submitted answer or be null.

## 6. Mock Interviews

### `POST /mock-interviews`

Creates a text mock interview.

Request:

```json
{
  "targetRoleId": "role_123",
  "topics": ["data_structures", "problem_solving"],
  "difficulty": "intermediate",
  "durationMinutes": 30
}
```

Response:

```json
{
  "data": {
    "sessionId": "sess_123",
    "status": "created",
    "configuration": {
      "difficulty": "intermediate",
      "durationMinutes": 30
    }
  }
}
```

### `POST /mock-interviews/{sessionId}/start`

Transitions a created session to `in_progress`.

### `GET /mock-interviews/{sessionId}`

Returns session status, configuration and permitted session content.

### `POST /mock-interviews/{sessionId}/responses`

Request:

```json
{
  "questionId": "q_123",
  "answerText": "My approach would be..."
}
```

Response contains the persisted response and next question/follow-up if available.

### `POST /mock-interviews/{sessionId}/finish`

Finishes the session and triggers report generation.

Response:

```json
{
  "data": {
    "sessionId": "sess_123",
    "status": "completed",
    "feedbackReportId": "fr_456"
  }
}
```

### `POST /mock-interviews/{sessionId}/abandon`

Marks the session abandoned according to the allowed state transition.

## 7. Progress and History

### `GET /progress/summary`

Returns:
- completed practice count;
- active plan progress;
- recent sessions;
- rubric trends where comparisons are valid;
- recommended next actions.

### `GET /practice/sessions`

Returns paginated current-user session history.

### `GET /practice/sessions/{sessionId}`

Returns session details and associated responses/reports after ownership authorization.

## 8. Billing and Credits

### `GET /billing/packages`

Returns active packages with currency, price, included units, usage definition and validity.

### `POST /billing/checkout`

Headers:
- `Idempotency-Key: <unique-client-generated-value>`

Request:

```json
{
  "packageId": "pkg_2hour"
}
```

Response:

```json
{
  "data": {
    "paymentId": "pay_123",
    "checkoutUrl": "https://payment-provider.example/checkout/session",
    "status": "pending"
  }
}
```

The example URL is illustrative only; use the actual provider-generated URL.

### `POST /billing/webhooks/{provider}`

- Publicly reachable endpoint with provider signature verification.
- Must reject invalid signatures.
- Must process provider event IDs idempotently.
- Must not trust client redirect state.
- Must write payment state and credit ledger changes transactionally where supported.

### `GET /billing/balance`

Returns the current user's available credit balance and unit definition.

### `GET /billing/transactions`

Returns paginated credit ledger history.

### `POST /billing/refund-request`

Creates a support/refund request; it does not directly mark a payment as refunded. Actual refund state must be reconciled with the payment provider.

## 9. Support and Account Privacy

### `POST /support/requests`

Request:

```json
{
  "category": "billing",
  "subject": "Payment status question",
  "message": "I completed checkout but my balance has not updated."
}
```

### `POST /privacy/export-request`

Creates an authenticated data export request.

### `POST /privacy/deletion-request`

Creates an authenticated account deletion request and returns its status.

Do not immediately hard-delete accounting records that must be retained under applicable law. Define anonymization and retention rules with legal review.

## 10. Admin API (restricted)

Examples:

- `POST /admin/questions`
- `PATCH /admin/questions/{questionId}`
- `POST /admin/questions/{questionId}/publish`
- `POST /admin/rubrics`
- `PATCH /admin/pricing/packages/{packageId}`
- `GET /admin/support/requests`
- `PATCH /admin/support/requests/{requestId}`

All admin routes require:
- authenticated user;
- server-verified admin role;
- input validation;
- audit event;
- least-privilege authorization.

## 11. Future API Surface (not MVP)

### Audio practice (P1)

- `POST /audio-sessions` — create an explicitly consented audio practice session.
- `POST /audio-sessions/{id}/start` — start capture after permission and consent.
- `POST /audio-sessions/{id}/stop` — stop capture.
- `GET /audio-sessions/{id}/transcript` — retrieve editable transcript.

Requirements:
- Capture only after user permission and consent.
- Persistent recording indicator and immediate stop control.
- No hidden microphone/system-audio capture.
- Retention and deletion policy must be defined before implementation.

### Screen-aware practice (P2)

Any screen analysis API must be scoped to user-authorized practice, require explicit selection and consent, show active capture status and support immediate stop. Do not build APIs for stealth, proctoring evasion or covert real-interview assistance.

## 12. State Machines

### Practice session

```mermaid
stateDiagram-v2
    [*] --> created
    created --> in_progress: start
    in_progress --> paused: pause
    paused --> in_progress: resume
    in_progress --> completed: finish
    paused --> completed: finish
    created --> abandoned: abandon
    in_progress --> abandoned: abandon
    paused --> abandoned: abandon
    in_progress --> failed: unrecoverable failure
    failed --> [*]
    completed --> [*]
    abandoned --> [*]
```

Only approved transitions are valid. Repeated finish requests should be idempotent or return a clear conflict.

### Payment

```mermaid
stateDiagram-v2
    [*] --> created
    created --> pending
    pending --> succeeded
    pending --> failed
    succeeded --> refunded
    succeeded --> partially_refunded
    failed --> [*]
    refunded --> [*]
    partially_refunded --> [*]
```

Payment state transitions must follow verified provider events and provider-specific semantics.

## 13. Validation and Security Rules

- Validate all request payloads against explicit schemas.
- Enforce resource ownership on every read, update and delete.
- Use allowlists for enum fields.
- Bound string lengths, array sizes, durations and pagination limits.
- Rate-limit AI generation and authentication endpoints.
- Sanitize AI-generated content before rendering.
- Verify payment webhooks and use idempotency.
- Avoid exposing internal prompt templates, API keys or stack traces.
- Use a correlation ID for support and debugging.
- Do not put raw interview answers in application logs by default.

## 14. API Test Checklist

- Unauthenticated request to protected endpoint returns 401.
- User A cannot read/update User B's plan, session, response, report or billing records.
- Invalid enum, oversized text and malformed payload are rejected.
- Duplicate checkout request with same idempotency key does not create duplicate fulfillment.
- Invalid payment webhook signature is rejected.
- Duplicate payment webhook event does not grant credits twice.
- AI malformed output is rejected or safely retried; no malformed report is shown.
- Finishing an already completed session does not create duplicate reports or charges.
- Deletion/export requests are authenticated and tracked.
- Admin routes reject candidate-role accounts.

## 15. Open API Decisions

- Cookie session vs bearer token.
- Exact auth callback and account recovery routes.
- Synchronous vs asynchronous AI report generation.
- WebSocket/SSE need for future streaming voice practice.
- File upload mechanism for resume support.
- Payment provider event schema.
- Exact rate limits and quota definitions.
- API versioning and deprecation policy.
