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
    "tables_count": 17,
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
    "index_embeddings": true
  }
  ```
- **Response (`200 OK`):**
  ```json
  {
    "document_id": 1,
    "concept_extraction_status": "completed",
    "concepts_saved": 5,
    "concepts_rejected": 0,
    "embedding_total_chunks": 4,
    "embedding_newly_indexed": 4,
    "embedding_skipped_existing": 0,
    "embedding_failed_chunks": 0,
    "warnings": []
  }
  ```
- **Errors:** `403 Forbidden`, `404 Not Found`, `429 Too Many Requests`, `502 Bad Gateway` / `503 Service Unavailable` (Gemini failures).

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
