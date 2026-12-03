# ConceptBridge AI — REST API Documentation

**Base URL (Local Development):** `http://127.0.0.1:8000`  
**Interactive OpenAPI Docs:**
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI Schema JSON: `http://127.0.0.1:8000/openapi.json`

---

## Authentication & Security Model

- All protected endpoints require `Authorization: Bearer <access_token>`.
- Student identity (`student_id`) is derived exclusively from the verified token — never passed from client query parameters or request bodies.
- Cross-student access attempts return `403 Forbidden` or `404 Not Found`.
- Standard error envelope (`4xx` / `5xx`):
  ```json
  {
    "detail": "Human-readable message",
    "error_code": "error_identifier"
  }
  ```

---

## 1. Health

### `GET /api/health`
- **Auth Required:** No
- **Response (`200 OK`):**
  ```json
  {
    "status": "ok",
    "app_name": "ConceptBridge AI",
    "database_valid": true,
    "tables_count": 24,
    "ai_configured": true,
    "llm_model": "gemini-3.5-flash-lite",
    "embedding_model": "gemini-embedding-001"
  }
  ```

---

## 2. Authentication

### `POST /api/auth/register`
- **Auth Required:** No
- **Request Body:**
  ```json
  {
    "name": "Aarav Sharma",
    "email": "aarav@example.com",
    "password": "StrongPassword123!"
  }
  ```
- **Response (`201 Created`):**
  ```json
  {
    "access_token": "v1.<payload>.<signature>",
    "token_type": "bearer",
    "expires_at": 1796340000,
    "student": {
      "id": 1,
      "name": "Aarav Sharma",
      "email": "aarav@example.com",
      "is_active": true,
      "created_at": "2026-12-03 11:20:00",
      "updated_at": "2026-12-03 11:20:00"
    }
  }
  ```
- **Errors:** `409 Conflict` (duplicate email), `422 Unprocessable Entity` (invalid fields or password `< 8` chars).

### `POST /api/auth/login`
- **Auth Required:** No
- **Request Body:**
  ```json
  {
    "email": "aarav@example.com",
    "password": "StrongPassword123!"
  }
  ```
- **Response (`200 OK`):** Same `AuthTokenResponse` format as `/register`.
- **Errors:** `401 Unauthorized` (invalid email/password or inactive user).

### `POST /api/auth/logout`
- **Auth Required:** Yes
- **Response (`200 OK`):**
  ```json
  { "message": "Logged out successfully.", "success": true }
  ```
- **Errors:** `401 Unauthorized` (missing, expired, or already-revoked token).

### `GET /api/auth/me`
- **Auth Required:** Yes
- **Response (`200 OK`):** `StudentPublic` object (`password_hash` never returned).

---

## 3. Dashboard

### `GET /api/dashboard/overview`
- **Auth Required:** Yes
- **Response (`200 OK`):**
  ```json
  {
    "student_id": 1,
    "student_name": "Aarav Sharma",
    "document_count": 2,
    "concept_count": 8,
    "embedded_chunks_count": 10,
    "total_chunks_count": 10,
    "active_conversations_count": 1,
    "total_quizzes_attempted": 1,
    "diagnostic_quiz_accuracy": 80.0,
    "total_practice_sessions": 1,
    "practice_accuracy": 100.0,
    "study_plan_completion_pct": 25.0,
    "strong_concepts_count": 3,
    "weak_concepts_count": 2,
    "knowledge_gaps": [],
    "recent_recommendations": []
  }
  ```

---

## 4. Documents

### `POST /api/documents/upload`
- **Auth Required:** Yes
- **Request:** `multipart/form-data` with `file` (`.pdf` only, MIME `application/pdf`, max configured size e.g. `25 MB`).
- **Response (`201 Created`):**
  ```json
  {
    "document_id": 1,
    "filename": "algorithms.pdf",
    "file_size": 14520,
    "page_count": 3,
    "processed_page_count": 3,
    "chunk_count": 4,
    "status": "completed",
    "warnings": []
  }
  ```
- **Errors:** `400 Bad Request` (invalid/corrupted/empty PDF), `413 Content Too Large`, `415 Unsupported Media Type`.

### `GET /api/documents`
- **Auth Required:** Yes
- **Response (`200 OK`):** Array of `DocumentSummary` objects owned by the student.

### `GET /api/documents/{document_id}`
- **Auth Required:** Yes (`include_chunks` query param defaults to `true`)
- **Response (`200 OK`):** `DocumentDetailResponse` including `chunks` and `embedded_chunks_count`.
- **Errors:** `403 Forbidden`, `404 Not Found`.

### `DELETE /api/documents/{document_id}`
- **Auth Required:** Yes
- **Response (`200 OK`):** `{ "message": "Document 1 deleted successfully.", "success": true }`
- **Errors:** `403 Forbidden`, `404 Not Found`, `409 Conflict` (if referenced by concepts or quizzes).

### `POST /api/documents/{document_id}/process`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "extract_concepts": true,
    "index_embeddings": false
  }
  ```
- **Response (`200 OK`):**
  ```json
  {
    "document_id": 1,
    "concept_extraction_status": "completed",
    "concepts_saved": 5,
    "concepts_rejected": 0,
    "embedding_total_chunks": 0,
    "embedding_newly_indexed": 0,
    "embedding_skipped_existing": 0,
    "embedding_failed_chunks": 0,
    "warnings": []
  }
  ```
- **Errors:** `403 Forbidden`, `404 Not Found` (`extract_concepts` runs 100% locally via rule-based extraction; `429`/`502`/`503` apply only when `index_embeddings: true` invokes Gemini embeddings).

---

## 5. Concepts

### `GET /api/concepts`
- **Auth Required:** Yes (optional query param `?document_id=1`)
- **Response (`200 OK`):** Array of `ConceptSummary`.

### `GET /api/concepts/{concept_id}`
- **Auth Required:** Yes
- **Response (`200 OK`):** `ConceptSummary`.
- **Errors:** `403 Forbidden`, `404 Not Found`.

### `POST /api/concepts/{concept_id}/explain`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "style": "Beginner",
    "target_difficulty": "Beginner"
  }
  ```
  Supported styles: `"Explain Like I'm a Beginner"` (`"Beginner"`), `"Simple Explanation"` (`"Simple"`), `"Step-by-Step Explanation"` (`"Step-by-Step"` / `"Detailed"`), `"Real-World Example"`, `"Analogy-Based Explanation"` (`"Analogy"`).
- **Response (`200 OK`):** `ConceptExplainResponse` with `summary`, `explanation`, `step_by_step_points`, `example_or_analogy`, `key_takeaways`, `source_pages`, and `grounded_evidence`.

---

## 6. Diagnostic Quizzes

### `POST /api/quizzes/generate`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "document_id": 1,
    "question_count": 5,
    "difficulty": "Beginner",
    "title": "Algorithms Diagnostic"
  }
  ```
  (`question_count`: `5`, `10`, or `15`; `difficulty`: `Beginner`, `Intermediate`, `Advanced`, `Mixed`).
- **Response (`201 Created`):** `QuizDetailPublic` (`correct_answer` and `explanation` strictly omitted!).

### `GET /api/quizzes`
- **Auth Required:** Yes
- **Response (`200 OK`):** Array of `QuizSummary`.

### `GET /api/quizzes/{quiz_id}`
- **Auth Required:** Yes
- **Response (`200 OK`):** `QuizDetailPublic` (questions & options only — answer keys remain hidden).

### `POST /api/quizzes/{quiz_id}/submit`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "answers": {
      "1": "O(log n)",
      "2": "Sorting is required"
    },
    "allow_retake": false
  }
  ```
- **Response (`200 OK`):** `QuizResultsResponse` (`score_percentage`, `correct_answers`, `question_feedback` including explanations/citations, `concept_performance`, `areas_requiring_revision`).
- **Errors:** `403 Forbidden`, `404 Not Found`, `409 Conflict` on duplicate submission when `allow_retake=false` or re-submitting the same `attempt_id`.

### `GET /api/quizzes/{quiz_id}/results`
- **Auth Required:** Yes (optional `?attempt_id=1`)
- **Response (`200 OK`):** `QuizResultsResponse`.
- **Errors:** `404 Not Found` if no submitted attempt exists.

---

## 7. Practice Zone

### `POST /api/practice/generate`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "concept_id": 1,
    "question_count": 5,
    "target_difficulty": "Intermediate"
  }
  ```
  (`question_count`: `3`, `5`, or `10`).
- **Response (`201 Created`):** `PracticeGenerateResponse` containing `session_id` and public `questions` without `correct_answer` or `explanation`.

### `POST /api/practice/{session_id}/submit`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "answers": {
      "0": "O(log n)",
      "1": "Divide search space in half"
    },
    "update_performance": true
  }
  ```
- **Response (`200 OK`):** `PracticeResultResponse` with deterministic grading and grounded feedback.
- **Errors:** `403 Forbidden`, `404 Not Found`, `409 Conflict` if `session_id` was already submitted.

### `GET /api/practice/history`
- **Auth Required:** Yes (optional `?concept_id=`)
- **Response (`200 OK`):** Array of submitted `PracticeHistoryItem` records owned by the caller.

---

## 8. Advanced Learning Analytics

All endpoints accept optional query parameter `?date_range=7d|30d|90d|all` (default `all`). Diagnostic quiz accuracy and practice accuracy are always reported separately.

- `GET /api/analytics/overview` → `AnalyticsOverviewResponse`
- `GET /api/analytics/trends` → `AnalyticsTrendsResponse`
- `GET /api/analytics/concepts` → `AnalyticsConceptsResponse`
- `GET /api/analytics/study-plans` → `AnalyticsStudyPlansResponse`
- `GET /api/analytics/export` → `text/csv` download scoped strictly to the authenticated student.

---

## 9. Learning Assistant (Grounded Chat)

### `POST /api/chat/conversations`
- **Auth Required:** Yes
- **Request Body:** `{ "title": "Algorithms Q&A", "document_id": 1 }` (`document_id` optional)
- **Response (`201 Created`):** `ConversationDetailResponse`.

### `GET /api/chat/conversations`
- **Auth Required:** Yes (optional `?include_archived=false`)
- **Response (`200 OK`):** Array of `ConversationSummary`.

### `GET /api/chat/conversations/{conversation_id}`
- **Auth Required:** Yes
- **Response (`200 OK`):** `ConversationDetailResponse` with chronological `messages` and verified `source_references`.

### `POST /api/chat/conversations/{conversation_id}/messages`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "question": "Which search approach achieves logarithmic complexity?",
    "document_id": 1,
    "explanation_style": "Step-by-Step",
    "top_k": 5
  }
  ```
- **Response (`200 OK`):** `AssistantTurnResponse` (`answer`, `insufficient_evidence`, verified `source_references`, `follow_up_suggestions`, `matched_concepts`).

### `PATCH /api/chat/conversations/{conversation_id}`
- **Auth Required:** Yes
- **Request Body:** `{ "title": "Updated Title" }`
- **Response (`200 OK`):** Updated `ConversationSummary`.

### `DELETE /api/chat/conversations/{conversation_id}`
- **Auth Required:** Yes (optional `?clear_only=false`)
- **Response (`200 OK`):** `APIMessageResponse`.

---

## 10. Study Planner

### `POST /api/study-plans/generate`
- **Auth Required:** Yes
- **Request Body:**
  ```json
  {
    "daily_minutes": 30,
    "duration_days": 7,
    "intensity": "Balanced",
    "preferred_days": ["Mon", "Wed", "Fri"],
    "use_ai_personalization": false
  }
  ```
- **Response (`201 Created`):** `StudyPlanGeneratedResponse` with `plan` (`activities` sorted by date), `ai_personalized`, `concept_priorities`.

### `GET /api/study-plans`
- **Auth Required:** Yes (optional `?include_archived=true`)
- **Response (`200 OK`):** Array of `StudyPlanDetailResponse`.

### `GET /api/study-plans/{plan_id}`
- **Auth Required:** Yes
- **Response (`200 OK`):** `StudyPlanDetailResponse`.

### `PATCH /api/study-plans/{plan_id}/activities/{activity_id}`
- **Auth Required:** Yes
- **Request Body:** `{ "completion_status": "completed" }` (`pending`, `in_progress`, `completed`, `skipped`)
- **Response (`200 OK`):** Updated `StudyPlanDetailResponse` with recalculated `completion_percentage` and `completed_minutes`.

### `DELETE /api/study-plans/{plan_id}`
- **Auth Required:** Yes
- **Response (`200 OK`):** `{ "message": "Study plan 1 deleted successfully.", "success": true }`

---

## 11. React Frontend Workspace Compatibility Endpoints

All routes below reuse the Python SQLite schema, PyMuPDF PDF processor, Gemini engine, Phase 5 quiz evaluator, Phase 6 gap/recommender modules, and Phase 8/9 hybrid retrieval assistant, authenticating via either `Authorization: Bearer <token>` or HttpOnly `cb_session` cookie (requiring `X-Requested-With: ConceptBridgeAI` or trusted same-origin on mutations).

- `POST /api/auth/demo` → Ensures isolated demo student (`alex.chen@university.edu`) with preloaded sample SQLite subjects, concepts, and sample assessment; sets `cb_session` cookie and returns `{ user, token, access_token, subjects }`.
- `POST /api/auth/forgot-password` → Returns honest email-recovery configuration status (`{ ok: false, recoveryConfigured: false, message }`) when automated SMTP recovery is not configured on this local server.
- `PUT /api/auth/language` (and `PATCH /api/auth/language`) → Persists student language onboarding selection (`{ "language": "english" | "hindi" | "kannada" }`) to `students.preferred_language` and sets `students.language_onboarded_at` → `{ ok: true, preferredLanguage, languageOnboarded, user }`.
- `GET /api/dashboard/metrics` → Returns live student dashboard telemetry from SQLite (`studyStreakDays`, `learningMinutesTotal`, `todayActionsCount`, `todayMinutes`, `weeklyLearningChart`, `recentActivity`, `revisionHistory`).
- `GET /api/subjects` → Returns `{ subjects }` (`Subject[]`) owned by the caller.
- `POST /api/subjects` → Creates a new subject (`{ name, category, level, description, pedagogyFocus }`) → `201 { subject }`.
- `PATCH /api/subjects/{subject_id}` → Updates subject metadata (`{ name, category, level, description }`) → `{ subject }`.
- `DELETE /api/subjects/{subject_id}` → Cascades deletion across owned subject chapters, documents, chunks, embeddings, concepts, chats, and quizzes → `{ ok: true, success: true }`.
- `GET /api/subjects/{subject_id}/materials` → Returns `{ materials }` for an owned subject.
- `DELETE /api/subjects/{subject_id}/materials/{material_id}` → Deletes an uploaded material (and cascades associated chapters/chunks/document-scoped concepts) from an owned subject → `{ ok: true, subject }`.
- `POST /api/subjects/{subject_id}/concepts` → Adds a concept node to an owned subject → `201 { concept, subject }`.
- `PATCH /api/subjects/{subject_id}/concepts/{concept_id}` → Updates `mastery`, `status`, `lastReviewedAt`, `nextRevisionAt`, `practiceCount`, `action`, and `note`, syncing `concept_performance`, `revision_history_json`, and `learning_progress` → `{ concept, subject }`.
- `POST /api/revision/auto-schedule` → Persists `nextRevisionAt` dates exclusively for owned concepts → `{ ok: true, count }`.
- `POST /api/revision/reschedule` → Updates `nextRevisionAt` for an owned concept and appends a `"rescheduled"` entry to `revision_history_json` → `{ ok: true, concept, subject }`.
- `POST /api/materials/analyze` (alias `/api/analyze-material`) → Validates & extracts base64 `.pdf` (PyMuPDF + optional local Tesseract OCR), `.pptx` (`python-pptx`), `.ppt` (optional LibreOffice), `.png`/`.jpg`/`.jpeg` (Pillow + Tesseract OCR), or `.txt`/`.md`/pasted notes locally with zero LLM calls, detects SHA-256 duplicates, and runs rule-based extraction (`analyze_material_locally`) → `{ analysis, extractionMeta }`.
- `POST /api/materials/confirm` → Saves document (`source_format`), chunks (`chunk_text`), chapters, extracted concepts (with keywords, key points, examples, importance scores, source pages/slides, evidence, prerequisite/related IDs) into SQLite with zero LLM calls → `201 { subject }`.
- `POST /api/tutor` → Accepts `{ subjectId, message, mode, conceptId, chapterId, language }` and calls Phase 8/9 `ask_learning_assistant` (`HybridDocumentRetriever` + citation validation + prompt-injection protection) or concept-grounded `GeminiAIEngine` in the resolved `english` / `hindi` / `kannada` language, persisting turns into `chat_conversations` / `chat_messages` → `{ reply, userMessage, assistantMessage }`.
- `POST /api/concepts/{concept_id}/explain` → Generates/retrieves adaptive concept explanation respecting optional `language` (`english`, `hindi`, `kannada`).
- `POST /api/assessments/generate` (alias `/api/generate-assessment`) → Accepts `{ subjectId, chapterId, conceptId, mode, questionCount, difficulty, language }`, generates grounded MCQs, persists `quizzes` + `quiz_questions`, and returns `{ assessment: { id, title, questions } }` **with `correctIndex` and `explanation` strictly omitted pre-submission**.
- `POST /api/assessments/submit` → Evaluates deterministically via `submit_quiz_and_evaluate` (`409` on duplicate submit), optionally records `timeTakenSeconds`, updates concept mastery/revision dates & `concept_performance`, diagnoses misconceptions/recommendations (respecting student `language`), and returns `{ assessment, subject }`.
- `GET /api/assessments` → Lists completed assessment review summaries strictly owned by the authenticated student (`?subjectId=` optional filter).
- `GET /api/assessments/{assessment_id}/review` → Enforces ownership (`403` cross-student, `404` missing/unsubmitted) and returns complete grounded question-by-question review (`questionNumber`, `prompt`, `options`, `selectedIndex`, `correctIndex`, `status`, `explanation`, `sourcePages`, `sourceReference`, `sourceEvidence`, `topicBreakdown`, `timeTakenSeconds`, `performanceStatus`).

---

## 12. Subscriptions, 15-Day Free Trial, Razorpay Billing & Multilingual TTS

### Subscription & Payment Endpoints (`/api/subscription/*`)
- `GET /api/subscription/plans` → Public plans catalog (`Free Trial`, `Student Basic`, `Student Pro`), configurable pricing (`BASIC_PLAN_PRICE_INR`, `PRO_PLAN_PRICE_INR`), `trialDays`, `taxRatePercent`, `cancellationPolicy`, `razorpayMode`, `supportedMethods`, and gateway availability.
- `GET /api/subscription/status` → Authenticated student's live subscription state (`status`, `hasAccess`, `planCode`, `trialDaysRemaining`, `trialExpiresAt`, `currentPeriodStart`, `currentPeriodEnd`, `renewalAmountInr`, `cancelAtPeriodEnd`, prefilled `billingProfile`, and verified `billingHistory` with invoice metadata).
- `POST /api/subscription/checkout` → Validates `planCode` (`student_basic` | `student_pro`) plus optional billing details (`billingName`, `billingEmail`, `billingAddress`, `billingState`, `billingPincode`), computes server-side `amountPaise` + `taxPaise`, persists `payment_orders`, and creates an official Razorpay Order (`RAZORPAY_MODE`) or non-production sandbox order. Returns `503` when Razorpay is unconfigured in production/non-sandbox mode.
- `GET /api/subscription/orders/{order_id}` → Returns authoritative backend order status (`created`, `paid`, `failed`, `cancelled`) and receipt verification status for pending payment checks.
- `POST /api/subscription/orders/{order_id}/cancel` → Records a cancelled checkout cleanly (`cancelled`) without activating any subscription.
- `POST /api/subscription/orders/{order_id}/fail` → Records a gateway-reported checkout failure cleanly (`failed`) without activating any subscription.
- `POST /api/subscription/verify` → Verifies Razorpay HMAC-SHA256 signature (`razorpay_order_id|razorpay_payment_id` via `RAZORPAY_KEY_SECRET`, or sandbox secret in non-production sandbox mode), rejects forged signatures with `400`, generates verified `receipt_number` in `payment_transactions`, and activates `student_subscriptions`.
- `POST /api/subscription/webhook` → Verifies `X-Razorpay-Signature` with `RAZORPAY_WEBHOOK_SECRET`, deduplicates `X-Razorpay-Event-Id` / event IDs via `payment_webhook_events`, and processes `payment.captured`, `payment.failed`, and `refund.processed`.
- `POST /api/subscription/cancel` → Cancels an active paid plan according to `SUBSCRIPTION_CANCELLATION_POLICY` (`period_end` preserves access until `current_period_end`; `immediate` revokes access immediately).
- **Entitlement Enforcement:** Expired/unpaid non-demo accounts receive HTTP `402 Payment Required` when calling AI tutoring, concept explanation, quiz generation, practice generation, study plan, or TTS endpoints, while keeping read access to existing subjects, notes, analytics, and history intact.

### Multilingual Voice & TTS Endpoints (`/api/voice/*`)
- `GET /api/voice/capabilities` → Returns `{ configured, provider, defaultLanguage, supportedLanguages, voices, voiceCatalog, reason, message }` reporting backend TTS readiness (`en-IN`, `hi-IN`, `kn-IN`) without exposing credentials.
- `POST /api/voice/synthesize` (compatibility alias `POST /api/voice/tts`) → Accepts `{ text, language, voice }`, normalizes `en-IN` / `hi-IN` / `kn-IN`, splits long multilingual/Kannada text cleanly under Google's 5 KB UTF-8 limit, synthesizes `audio/mpeg` using Google Cloud Text-to-Speech (`GOOGLE_APPLICATION_CREDENTIALS` service account via `google-cloud-texttospeech` SDK or `TTS_API_KEY` REST / `custom_http`), caches clips under `TTS_CACHE_DIR`, and returns binary `audio/mpeg` with `X-ConceptBridge-Language`, `X-ConceptBridge-Voice`, and `X-ConceptBridge-Audio-Format` response headers. Defaults: `en-IN-Standard-A`, `hi-IN-Standard-A`, `kn-IN-Standard-A`. Returns `503` when server credentials are missing.

