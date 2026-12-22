# Software Requirements Specification (SRS)

**Product:** AI Interview Preparation & Coaching Platform  
**Version:** 0.1  
**Status:** Draft for product-owner and engineering review  
**Parent document:** `AI_Interview_Coach_PRD_v1.docx` / PRD v0.1

> This SRS translates the approved product direction into testable software requirements. It is implementation-neutral. Technology providers, numeric service levels and unresolved business rules must be confirmed before they become commitments.

---

## 1. Purpose

Specify the functional and quality requirements for the first release of an AI-powered interview preparation platform. The MVP helps candidates select a target role, receive a preparation plan, practice behavioral and technical questions, complete text-based mock interviews, review evidence-linked feedback and track progress.

## 2. Scope

### 2.1 In scope for MVP (P0)

- Account registration, authentication and profile management.
- Role-based onboarding and preparation-plan generation.
- Candidate dashboard.
- Searchable/filterable question bank.
- Behavioral answer coaching using the STAR framework.
- Text-based mock interview sessions.
- Structured AI feedback reports.
- Practice history and progress tracking.
- Free usage allowance and paid-credit foundation.
- Privacy, consent, account deletion and support workflows.

### 2.2 Out of scope for MVP

- Covert assistance during a real hiring assessment.
- Proctoring, screen-monitoring or assessment-control evasion.
- Hidden audio, screen or keystroke capture.
- Desktop overlay or screen-aware assistant.
- Live voice interviewer, unless separately approved as a release addition.
- Mentor marketplace and broad industry coverage beyond the initial validated segment.
- Guaranteed hiring outcomes or interview pass predictions.

### 2.3 Intended users

1. Student / early-career candidate.
2. Experienced job seeker.
3. Career mentor / placement coach (future administrative or mentor workflow; not required for the candidate MVP).

## 3. Definitions

| Term | Definition |
|---|---|
| Candidate | Authenticated end user preparing for interviews. |
| Target role | Role, seniority and domain selected by a candidate. |
| Preparation plan | Ordered goals and practice activities generated for a target role. |
| Question | Curated interview prompt with category, difficulty, tags and optional rubric. |
| Practice session | A candidate's attempt at one or more questions. |
| Mock interview | A simulated interview conducted for practice, not a real hiring assessment. |
| STAR | Situation, Task, Action and Result. |
| Feedback report | Structured evaluation and improvement recommendations for a response or session. |
| Credit ledger | Auditable record of granted, purchased, consumed and refunded usage units. |

## 4. Assumptions and Constraints

- The first supported audience is English-speaking students and early-career technology candidates.
- Text is the baseline interaction mode for the MVP.
- The platform will use an external AI provider through a server-side abstraction; provider selection remains TBD.
- A payment provider will be selected before paid launch; provider and tax treatment remain TBD.
- Raw audio and screen capture are not required for MVP.
- AI-generated evaluations are coaching feedback, not objective hiring predictions.
- The product must not claim undetectability, zero latency, perfect accuracy or guaranteed job outcomes.
- The final technology stack and deployment environment must be confirmed against the actual repository and team capability.

## 5. Functional Requirements

Priority: **P0** = MVP must-have; **P1** = post-MVP; **P2** = later/validate.

### 5.1 Identity and account

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-AUTH-001 | P0 | The system shall allow a user to register using an approved authentication method. | A valid registration creates one user identity; duplicate identities are rejected safely. |
| FR-AUTH-002 | P0 | The system shall allow an authenticated user to sign in and sign out. | Session state is established and invalidated correctly. |
| FR-AUTH-003 | P0 | The system shall support account recovery. | A user can complete the configured recovery flow without exposing whether another person's account exists. |
| FR-AUTH-004 | P0 | The system shall authorize access to user-owned resources. | Cross-user access attempts are denied server-side. |
| FR-AUTH-005 | P0 | The system shall allow a user to request account deletion. | Deletion is confirmed, processed under the retention policy and reflected in dependent data handling. |

### 5.2 Candidate profile and onboarding

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-PROF-001 | P0 | The system shall collect target role, experience level, skills, preferred language and preparation preferences. | Required fields are validated; optional fields can be skipped. |
| FR-PROF-002 | P0 | The system shall allow users to edit profile information. | Updated values persist and appear in subsequent sessions. |
| FR-PROF-003 | P0 | The system shall optionally collect an interview date or preparation timeline. | Missing dates do not block onboarding. |
| FR-ONB-001 | P0 | The system shall provide a baseline assessment or equivalent skill self-assessment. | The user can complete or skip the baseline according to the approved flow. |
| FR-ONB-002 | P0 | The system shall generate a preparation plan from the available profile and assessment data. | Plan includes goals and recommended activities; missing context is not silently invented. |

### 5.3 Preparation plan and dashboard

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-PLAN-001 | P0 | The system shall display the active preparation plan. | User sees goals, activities, completion state and next recommended action. |
| FR-PLAN-002 | P0 | The system shall allow users to view plan progress. | Progress reflects persisted activity state. |
| FR-DASH-001 | P0 | The dashboard shall summarize the active plan, recent practice and progress. | Empty, loading, error and populated states are implemented. |
| FR-DASH-002 | P0 | The dashboard shall link to the next recommended practice action. | The action opens the correct activity for the signed-in user. |

### 5.4 Question bank

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-QBANK-001 | P0 | The system shall organize questions by category, topic and difficulty. | Each published question has required metadata. |
| FR-QBANK-002 | P0 | The system shall support question search and filtering. | Search/filter results match the selected criteria. |
| FR-QBANK-003 | P0 | The system shall show question details and practice instructions. | Candidate can open a question and begin practice. |
| FR-QBANK-004 | P0 | The system shall support curated rubrics or evaluation criteria. | Each rubric is versioned and associated with the applicable question or category. |

### 5.5 Behavioral / STAR coach

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-STAR-001 | P0 | The system shall accept a candidate's behavioral answer as text. | Text is stored against the correct user and practice attempt. |
| FR-STAR-002 | P0 | The system shall evaluate the answer against Situation, Task, Action and Result. | Output identifies each element as present, partial or missing, with supporting evidence. |
| FR-STAR-003 | P0 | The system shall assess clarity, ownership, specificity and outcome. | Feedback contains criterion-level observations and actionable suggestions. |
| FR-STAR-004 | P0 | The system shall not invent candidate facts or achievements. | Generated content is framed as a suggestion; unsupported metrics or events are not presented as facts. |
| FR-STAR-005 | P0 | The system shall allow a candidate to revise and retry an answer. | Each attempt remains associated with its session and can be compared over time. |

### 5.6 Text mock interview

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-MOCK-001 | P0 | The system shall allow a candidate to configure a mock interview by role, topic, difficulty and duration. | Valid configuration starts a new session. |
| FR-MOCK-002 | P0 | The system shall present interviewer-style questions. | Questions follow the session configuration and selected content. |
| FR-MOCK-003 | P0 | The system shall accept candidate responses and maintain session order. | Responses are attached to the correct question and session. |
| FR-MOCK-004 | P0 | The system shall support finishing or abandoning a session. | Session state is updated and recoverable according to the session policy. |
| FR-MOCK-005 | P0 | The system shall generate follow-up questions when appropriate. | Follow-ups are relevant to the response; otherwise the system proceeds without forcing one. |
| FR-MOCK-006 | P0 | The system shall produce a post-session report. | Report includes strengths, improvement areas and recommended exercises. |

### 5.7 Feedback and progress

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-FEED-001 | P0 | Feedback shall distinguish observed answer evidence from recommendations. | Every key observation is linked to a response excerpt or labeled rubric criterion. |
| FR-FEED-002 | P0 | Feedback shall communicate uncertainty and limitations. | The UI does not present AI scores as hiring probabilities. |
| FR-PROG-001 | P0 | The system shall save practice history. | User can access their own completed sessions. |
| FR-PROG-002 | P0 | The system shall show progress across comparable rubric dimensions. | Comparison uses compatible rubric versions or clearly indicates when comparison is not valid. |
| FR-PROG-003 | P0 | The system shall recommend next exercises from identified gaps. | Recommendations map to relevant topics or question-bank items. |

### 5.8 Billing and credits

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-BILL-001 | P0 | The system shall display the current plan, price and included usage before purchase. | User sees amount, currency, validity and usage definition before confirming. |
| FR-BILL-002 | P0 | The system shall record payment-provider events. | Payment events are verified and processed idempotently. |
| FR-BILL-003 | P0 | The system shall maintain an auditable credit ledger. | Grants, debits and refunds have immutable transaction records. |
| FR-BILL-004 | P0 | The system shall show available credits and usage history. | Displayed balance reconciles with ledger transactions. |
| FR-BILL-005 | P0 | The system shall handle failed, pending, successful and refunded payments. | Each state is visible and does not incorrectly grant or remove credits. |
| FR-BILL-006 | P0 | The system shall enforce usage limits server-side. | Client-side manipulation cannot increase available usage. |

### 5.9 Privacy, support and administration

| ID | Priority | Requirement | Acceptance criteria |
|---|---|---|---|
| FR-PRIV-001 | P0 | The system shall provide clear privacy and terms information. | Policies are accessible before account creation and purchase. |
| FR-PRIV-002 | P0 | The system shall provide data export/deletion workflows appropriate to the data held. | Requests are authenticated, tracked and completed under the published policy. |
| FR-SUP-001 | P0 | The system shall provide a support/contact path. | User can submit an issue and receive confirmation. |
| FR-ADM-001 | P0 | Authorized administrators shall manage question content and pricing configuration. | Admin actions are permission-checked and audited. |
| FR-ADM-002 | P0 | The system shall support role-based administrative access. | Candidate accounts cannot access admin operations. |

### 5.10 Post-MVP requirements

| ID | Priority | Requirement |
|---|---|---|
| FR-AUD-001 | P1 | Capture microphone audio only after explicit permission and session consent. |
| FR-AUD-002 | P1 | Display a persistent recording indicator and stop control during audio capture. |
| FR-AUD-003 | P1 | Provide editable speech transcripts for practice sessions. |
| FR-AUD-004 | P1 | Support voice-based mock interviewer interactions. |
| FR-CODE-001 | P1 | Provide coding-practice hints, edge-case discussion, complexity review and explanation feedback. |
| FR-SD-001 | P1 | Provide system-design prompts and rubric-based feedback. |
| FR-RES-001 | P1 | Support user-uploaded resumes and job descriptions with explicit consent and deletion controls. |
| FR-SCREEN-001 | P2 | Support user-selected screen/window analysis only in authorized practice sessions, with explicit start/stop and visible capture state. |

## 6. External Interface Requirements

### 6.1 User interface

- Responsive web interface for supported modern browsers.
- Semantic controls, keyboard navigation and accessible contrast.
- Clear loading, empty, success, permission-denied and failure states.
- Clear separation between candidate-authored content and AI-generated suggestions.
- No deceptive privacy or performance claims.

### 6.2 AI provider interface

- All model calls originate from the backend.
- Requests include task type, relevant context, prompt version and output schema.
- Responses are schema-validated before persistence or display.
- Provider failures produce controlled retries or a clear recoverable error.
- Sensitive data is minimized before transmission to providers.

### 6.3 Payment provider interface

- Server-side checkout/session creation.
- Signed webhook verification.
- Idempotent event processing.
- Reconciliation and refund support.
- No raw card data stored by the application unless a separately reviewed payment architecture requires it.

## 7. Non-Functional Requirements

| ID | Area | Requirement |
|---|---|---|
| NFR-SEC-001 | Security | Enforce authorization server-side for every private resource. |
| NFR-SEC-002 | Security | Store secrets outside source control and client bundles. |
| NFR-SEC-003 | Security | Use TLS for network traffic and encryption at rest for sensitive persisted data. |
| NFR-SEC-004 | Security | Apply rate limits and abuse controls to authentication and AI endpoints. |
| NFR-PRIV-001 | Privacy | Collect only data needed for the stated product purpose. |
| NFR-PRIV-002 | Privacy | Publish retention periods and deletion behavior for each stored data category. |
| NFR-REL-001 | Reliability | Handle provider outages without corrupting session or billing state. |
| NFR-REL-002 | Reliability | Persist session state at safe checkpoints. |
| NFR-PERF-001 | Performance | Establish p50/p95 baselines during beta; do not publish unmeasured latency claims. |
| NFR-ACC-001 | Accessibility | Support keyboard operation, semantic labels and readable contrast. |
| NFR-OBS-001 | Observability | Record errors, latency, provider cost and payment state without unnecessary sensitive content. |
| NFR-MAINT-001 | Maintainability | Version prompts, rubrics and API contracts. |
| NFR-SCAL-001 | Scalability | Keep AI provider calls and background work behind service boundaries so they can be scaled independently. |

## 8. Data Requirements

Core entities:

- User
- CandidateProfile
- TargetRole
- PreparationPlan
- PlanItem
- Question
- Rubric
- PracticeSession
- Response
- FeedbackReport
- CreditLedgerEntry
- Payment
- ConsentRecord
- AuditEvent
- SupportRequest

Refer to `04_Database_Design.md` for proposed entities, relationships and constraints.

## 9. AI Output Contract

AI output must be structured and validated. At minimum:

- `summary`: concise assessment.
- `strengths[]`: each item includes an observation and evidence.
- `improvements[]`: each item includes a gap, explanation and actionable suggestion.
- `rubric_scores[]`: criterion, score/level, rationale and evidence.
- `next_steps[]`: recommended practice action.
- `uncertainties[]`: missing context or limits that affect confidence.

Scores must use a documented rubric scale. They must not be converted into a probability of getting hired.

## 10. Error Handling

The system shall provide stable error categories, including:

- Authentication required / session expired.
- Validation failure.
- Resource not found.
- Permission denied.
- Usage limit reached.
- AI provider unavailable / timeout / invalid response.
- Payment pending / failed / verification failed.
- Session state conflict.
- Rate limit exceeded.
- Internal error with a correlation identifier.

Sensitive provider payloads and private user content must not be exposed in error messages.

## 11. Acceptance and Verification

Each P0 requirement must be verified by one or more of:

- Unit tests for business rules and validation.
- Integration tests for database, AI-provider adapter and payment events.
- End-to-end tests for onboarding, practice, feedback, progress and billing.
- Authorization tests proving users cannot access other users' data.
- AI evaluation tests using a human-reviewed evaluation set.
- Manual accessibility and usability review.
- Security review and dependency scan before public launch.

## 12. Release Exit Criteria

The MVP is ready for release only when:

1. All P0 user journeys pass end-to-end tests.
2. Cross-user authorization tests pass.
3. Credit ledger and payment webhook behavior is verified, including duplicate events.
4. AI output schema validation and evaluation results are documented.
5. Privacy, terms, refund and support information is published.
6. Account deletion and data-retention behavior is tested.
7. Monitoring, backups, incident response and rollback procedures are ready.
8. Product copy contains no unsupported stealth, accuracy, latency or hiring-outcome claims.

## 13. Open Items

- Final product name and domain.
- Final target role family for the first public cohort.
- Authentication provider and sign-in methods.
- AI model provider(s), hosting and region.
- Payment gateway, tax handling, refunds and credit validity.
- Exact data retention periods.
- Numeric performance and availability targets after beta baselining.
- Final technology stack after repository and deployment review.
