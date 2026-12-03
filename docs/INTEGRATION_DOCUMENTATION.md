# ConceptBridge AI — Frontend ↔ FastAPI Integration Guide

This guide documents how a React (Vite / TypeScript) client communicates with the FastAPI REST backend located in `backend/`. Every endpoint below matches the active routes in `backend/api/routes/`.

---

## 1. Base Configuration & CORS

- **Backend Base URL (Local):** `http://127.0.0.1:8000`
- **Default Allowed Origins (`CORS_ALLOWED_ORIGINS`):**
  - `http://localhost:3000`, `http://127.0.0.1:3000`
  - `http://localhost:5173`, `http://127.0.0.1:5173`
- Allowed methods: `GET`, `POST`, `PATCH`, `PUT`, `DELETE`, `OPTIONS`
- Allowed headers: `Authorization`, `Content-Type`, `Accept`

Configure `VITE_API_BASE_URL=http://127.0.0.1:8000` in your frontend environment and verify readiness via:
- `GET /api/health` (no auth required)

---

## 2. Authentication Flow

1. **Register (`POST /api/auth/register`)** or **Login (`POST /api/auth/login`)** with JSON credentials.
   - Response returns `{ access_token, token_type: "bearer", expires_at, student }`.
2. Store `access_token` securely on the client and attach to all protected API requests:
   ```http
   Authorization: Bearer <access_token>
   ```
3. **Session Validation (`GET /api/auth/me`):** Call on app load to hydrate the signed-in student profile. If `401 Unauthorized` is returned (expired or revoked token), clear local token and redirect to login.
4. **Logout (`POST /api/auth/logout`):** Invalidates the token server-side in `auth_revoked_tokens` before clearing client state.

> **Important:** Never send `student_id` in query strings or request bodies; the backend derives identity solely from the verified Bearer token and returns `403 Forbidden` for cross-student access attempts.

---

## 3. Error Envelope & HTTP Status Handling

All error responses follow a uniform JSON envelope:

```json
{
  "detail": "Human-readable error message",
  "error_code": "machine_readable_code"
}
```

Frontend clients should handle:
- `401` → Unauthenticated / expired or revoked token (re-authenticate)
- `403` → Resource belongs to another student
- `404` → Missing document, concept, quiz, conversation, or study plan
- `409` → Duplicate email, duplicate quiz/practice submission, or document delete blocked by dependent records
- `413` → File or payload exceeds `MAX_UPLOAD_SIZE_MB` / `MAX_API_REQUEST_BYTES`
- `415` → Non-PDF upload rejected
- `422` → Pydantic request validation error
- `429` / `502` / `503` → Gemini rate-limit, upstream auth/model error, or transient network unavailability

---

## 4. Core User Workflows

### A. Dashboard Overview
- `GET /api/dashboard/overview` → Returns document/concept/embedding counts, diagnostic vs. practice accuracies, study plan progress percentage, `knowledge_gaps`, and `recent_recommendations`.

### B. PDF Upload & AI Processing
1. `POST /api/documents/upload` using `multipart/form-data` (`file` field; do **not** manually set `Content-Type` header so the browser supplies the multipart boundary).
2. `POST /api/documents/{document_id}/process` with JSON `{ "extract_concepts": true, "index_embeddings": true }` to run Gemini concept extraction and `gemini-embedding-001` vector indexing.
3. `GET /api/documents`, `GET /api/documents/{document_id}`, `DELETE /api/documents/{document_id}`.

### C. Concepts & Adaptive Explanations
- `GET /api/concepts` (optional `?document_id=`)
- `GET /api/concepts/{concept_id}`
- `POST /api/concepts/{concept_id}/explain` with `{ "style": "Beginner", "target_difficulty": "Beginner" }`

### D. Diagnostic Quizzes
1. `POST /api/quizzes/generate` (`{ document_id, question_count: 5|10|15, difficulty }`) → Returns `questions` **without** `correct_answer` or `explanation`.
2. `GET /api/quizzes` and `GET /api/quizzes/{quiz_id}` → List or resume quiz (answer keys stay hidden).
3. `POST /api/quizzes/{quiz_id}/submit` with `{ "answers": { "<question_id>": "<chosen_option>" }, "allow_retake": false }` → Returns deterministic scores, per-question feedback, and concept performance. Duplicate submits return `409`.
4. `GET /api/quizzes/{quiz_id}/results` (optional `?attempt_id=`) → View stored evaluation breakdown.

### E. Targeted Practice Zone
1. `POST /api/practice/generate` (`{ concept_id, question_count: 3|5|10, target_difficulty }`) → Returns `{ session_id, questions }` without answer keys.
2. `POST /api/practice/{session_id}/submit` with `{ "answers": { "<question_index>": "<chosen_option>" } }` → Grades and updates concept mastery; duplicate submits return `409`.
3. `GET /api/practice/history` (optional `?concept_id=`)

### F. Grounded Learning Assistant Chat
1. `POST /api/chat/conversations` (`{ title, document_id }`)
2. `GET /api/chat/conversations` & `GET /api/chat/conversations/{conversation_id}`
3. `POST /api/chat/conversations/{conversation_id}/messages` (`{ question, document_id, explanation_style, top_k }`) → Returns verified `source_references`, `matched_concepts`, `follow_up_suggestions`, and `insufficient_evidence` flag.
4. `PATCH /api/chat/conversations/{conversation_id}` (rename) & `DELETE /api/chat/conversations/{conversation_id}` (delete or clear messages via `?clear_only=true`).

### G. Personalized Study Planner
1. `POST /api/study-plans/generate` (`{ daily_minutes, duration_days, intensity, preferred_days, use_ai_personalization }`)
2. `GET /api/study-plans` & `GET /api/study-plans/{plan_id}`
3. `PATCH /api/study-plans/{plan_id}/activities/{activity_id}` (`{ "completion_status": "completed" }`)
4. `DELETE /api/study-plans/{plan_id}`

### H. Analytics & CSV Export
- `GET /api/analytics/overview?date_range=7d|30d|90d|all`
- `GET /api/analytics/trends?date_range=...`
- `GET /api/analytics/concepts?date_range=...`
- `GET /api/analytics/study-plans?date_range=...`
- `GET /api/analytics/export?date_range=...` → Streams downloadable `text/csv` blob (fetch with `Authorization` header and trigger client Blob download).
