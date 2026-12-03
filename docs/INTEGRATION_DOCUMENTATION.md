# ConceptBridge AI — React Frontend ↔ FastAPI Integration Guide

This documentation describes how the integrated React frontend (`frontend/`) connects to the Python FastAPI backend (`backend/`) while preserving the original UI, styling, 3D Three.js visualizations, and client workflows.

---

## 1. Local Architecture & Connectivity

- **React Dev Server (`frontend/`):** Vite on `http://localhost:5173` (`npm run dev`).
  - `frontend/vite.config.ts` proxies `/api/*` requests directly to `http://127.0.0.1:8000` during local development.
  - Production / separated deployments set `VITE_API_BASE_URL=http://127.0.0.1:8000` (read in `frontend/src/utils/apiClient.ts`).
- **FastAPI Backend (`backend/`):** Uvicorn on `http://127.0.0.1:8000`.
  - CORS allows `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, `http://127.0.0.1:3000` with `allow_credentials=True` and headers `Authorization`, `Content-Type`, `Accept`, `X-Requested-With`.
- **Single Source of Truth:** All Gemini API calls (`gemini-3.5-flash-lite` & `gemini-embedding-001`) and SQLite persistence (`backend/data/conceptbridge.db`, `24` tables) execute strictly inside Python (`backend/`). Zero Gemini API keys exist in `frontend/`.

---

## 2. Authentication, Cookies & CSRF Security

1. **HttpOnly Session Cookie + Memory Bearer Fallback:**
   - `POST /api/auth/register`, `POST /api/auth/login`, and `POST /api/auth/demo` issue an HMAC-SHA256 signed expiring token set as an **HttpOnly** cookie (`cb_session`, `SameSite=Lax`) AND returned for in-memory header attachment (`memoryBearerToken` — **never** stored in `localStorage` or `sessionStorage`).
   - All `apiClient.ts` requests pass `credentials: 'include'` and `X-Requested-With: ConceptBridgeAI`.
2. **CSRF Guard:** Cookie-authenticated mutations (`POST`, `PATCH`, `PUT`, `DELETE`) without an `Authorization: Bearer` header require `X-Requested-With: ConceptBridgeAI` or a matching same-origin `Origin`, returning `403 Forbidden` otherwise.
3. **Session Hydration & Logout:**
   - On page load, `App.tsx` calls `fetchCurrentSession()` → `GET /api/auth/me`, receiving `{ authenticated, user, subjects }`.
   - `POST /api/auth/logout` revokes the token server-side in `auth_revoked_tokens` and clears `cb_session`.

---

## 3. Python SQLite ↔ React TypeScript Data Mapping

Implemented in [subject_ops.py](file:///e:/IGNITRON/ConceptBridgeAI/backend/database/subject_ops.py) against TypeScript types in [learning.ts](file:///e:/IGNITRON/ConceptBridgeAI/frontend/src/types/learning.ts):

| Frontend TypeScript Interface | Python SQLite Table(s) | Key Field Mappings & Rules |
|---|---|---|
| `ApiAuthUser` | `students` | `id` (stringified), `name`, `email`, `isDemo` (`is_demo`), `createdAt`; `password_hash` always stripped. |
| `Subject` | `subjects` | `id` (stringified), `name`, `category`, `level`, `description`, `pedagogyFocus`, `materials[]`, `chapters[]`, `concepts[]`, `conversations[]`, `assessments[]`. |
| `StudyMaterial` | `uploaded_documents` | `id`, `title`, `fileName` (`filename`), `fileHash`, `mimeType`, `summary`, `rawExcerpt`, `pageCount`, `totalChars`, `chaptersDetected`, `uploadedAt` (excludes internal manual-concept anchor rows). |
| `Chapter` | `chapters` | `id`, `title`, `order` (`sort_order`), `topics` (`topics_json`), `materialId` (`document_id`). |
| `ConceptNode` | `extracted_concepts` + `concept_performance` | `id`, `name` (`concept_name`), `chapterId`, `topic`, `summary` (`description`), `difficulty` (`beginner`→`foundational`, `intermediate`, `advanced`), `mastery`, `status` (`status_label`), resolved `prerequisites` & `relatedConcepts` string IDs, `keywords`, `sourcePages`, `importance`, `importanceScore`, `extractionSource`, `lastReviewedAt`, `nextRevisionAt`, `practiceCount`. |
| `TutorMessage` | `chat_conversations` + `chat_messages` | `id`, `role` (`'user' \| 'assistant'`), `content`, `mode`, `conceptId`, `createdAt`. |
| `AssessmentQuestion` / `AssessmentRecord` | `quizzes` + `quiz_questions` + `quiz_attempts` + `student_answers` | Pre-submit `generate` returns `{ id, conceptId, prompt, options }` **omitting `correctIndex` and `explanation`**. Post-submit `submit` grades deterministically via `quiz_evaluator.py`, updates `concept_performance` + mastery, blocks duplicates (`409`), and returns full `AssessmentRecord`. |

---

## 4. Connected Frontend API Client Functions

Every function in [apiClient.ts](file:///e:/IGNITRON/ConceptBridgeAI/frontend/src/utils/apiClient.ts) maps to live FastAPI routes:
- **Auth & Language Onboarding:** `fetchCurrentSession` (`GET /api/auth/me`), `registerAccount` (`POST /api/auth/register`), `loginAccount` (`POST /api/auth/login`), `loginDemoAccount` (`POST /api/auth/demo`), `logoutAccount` (`POST /api/auth/logout`), `updateStudentLanguageApi` (`PUT /api/auth/language`)
- **Dashboard & Analytics:** `fetchDashboardMetricsApi` (`GET /api/dashboard/metrics`)
- **Subjects, Materials & Revision:** `createSubjectApi` (`POST /api/subjects`), `updateSubjectApi` (`PATCH /api/subjects/{id}`), `deleteSubjectApi` (`DELETE /api/subjects/{id}`), `deleteMaterialApi` (`DELETE /api/subjects/{id}/materials/{materialId}`), `addConceptApi` (`POST /api/subjects/{id}/concepts`), `updateConceptProgressApi` (`PATCH /api/subjects/{id}/concepts/{conceptId}`), `applyAutoScheduleApi` (`POST /api/revision/auto-schedule`), `rescheduleRevisionApi` (`POST /api/revision/reschedule`)
- **Materials (Local `.pdf`/`.pptx`/`.ppt`/`.png`/`.jpg`/Notes Extraction):** `analyzeStudyMaterial` (`POST /api/materials/analyze`), `confirmMaterialSave` (`POST /api/materials/confirm`) — runs 100% locally without Gemini API calls.
- **AI & Voice Tutor + Concept Explanations:** `sendTutorMessage` (`POST /api/tutor`), `explainConceptApi` (`POST /api/concepts/{id}/explain`) — plus Web Speech API voice recognition/synthesis (`en-IN`, `hi-IN`, `kn-IN`) via `voiceEngine.ts`.
- **Assessments (Phase 5/6):** `generateSubjectAssessment` (`POST /api/assessments/generate`), `submitSubjectAssessment` (`POST /api/assessments/submit`)
