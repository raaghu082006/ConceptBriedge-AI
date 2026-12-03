# ConceptBridge AI — Python Backend

The `backend/` directory contains the complete Python domain logic, SQLite persistence layer, Gemini AI integration, FastAPI REST service, Streamlit UI, prompt templates, and automated test suite for ConceptBridge AI.

---

## Architecture Overview

```text
backend/
├── api/                 # FastAPI REST endpoints, Pydantic HTTP schemas, auth dependencies, middleware
├── config/              # Pydantic settings loader (supports backend/.env or repo root .env)
├── database/            # schema.sql (24 tables), WAL + foreign-key SQLite manager, atomic CRUD & migrations
├── modules/             # Business logic: auth, local PyMuPDF/Tesseract PDF ingestion, local rule-based concept
│                        # extractor, Gemini engine (tutor/quiz/explanations), practice, gap detection, analytics, planner
├── prompts/             # Versioned Gemini prompt templates for tutor/quiz/explanation features
├── pages/ & components/ # Multi-page Streamlit application & charts (entrypoint: app.py)
├── utils/               # Log rotation & secret redaction, validators, helpers, session state
├── tests/               # Pytest automated test suite (offline local extraction, mocked Gemini, temp SQLite DBs)
├── data/, logs/, uploads/ # Runtime storage folders (.gitkeep tracked; artifacts gitignored)
├── .env.example         # Placeholder environment configuration
├── app.py               # Streamlit entrypoint
└── requirements.txt     # Backend dependencies
```

---

## Key Design Principles

- **Portable Path Resolution:** `backend/config/settings.py` resolves `PROJECT_ROOT` to `backend/` dynamically using `Path(__file__).resolve().parent.parent`, so relative paths (`data/conceptbridge.db`, `uploads/`, `logs/`, `prompts/`) work consistently whether commands run from `ConceptBridgeAI/` or `ConceptBridgeAI/backend/`.
- **Strict Ownership & Auth Isolation:** `modules/auth.py` uses PBKDF2-HMAC-SHA256 (`240,000` iterations) password hashing and HMAC-SHA256 signed expiring Bearer tokens tracked against `auth_revoked_tokens`. Every protected FastAPI route resolves `student_id` from the token and verifies resource ownership (`403 Forbidden` on cross-student access).
- **Assessment Integrity:** Diagnostic quiz questions (`/api/quizzes/generate`, `/api/quizzes/{quiz_id}`) and practice questions (`/api/practice/generate`) omit `correct_answer` and `explanation` prior to submission and enforce `409 Conflict` against duplicate submissions.
- **Database Safety:** `database/db.py` initializes and migrates all `24` SQLite tables non-destructively with `PRAGMA foreign_keys = ON` and transactional rollback support.
- **Zero-LLM Multi-Format Document Extraction:** Reading `.pdf` (PyMuPDF + optional Tesseract OCR), `.pptx` (`python-pptx`), `.ppt` (optional LibreOffice conversion), `.png`/`.jpg`/`.jpeg` (Pillow + Tesseract OCR), `.txt`/`.md`, text cleaning, heading/list segmentation, keyword extraction, importance scoring, and definition-pattern concept extraction run 100% locally via `multi_format_extractor.py` + `rule_concept_extractor.py`, requiring no Gemini API key.
- **Secret Redaction:** `utils/logger.py` masks API keys (`AIza...`, `sk-...`, `Bearer ...`, `llm_api_key`, `secret`, `token`, `password`) automatically across logs and API error responses.

---

## Running Commands

### From Repository Root (`e:\IGNITRON\ConceptBridgeAI`)

```powershell
# Create venv & install
python -m venv backend\venv
.\backend\venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

# Run FastAPI backend
python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --reload

# Run Streamlit UI
python -m streamlit run backend\app.py --server.port 8501

# Run full test suite
python -m pytest -v
```

### From Inside `backend/` (`e:\IGNITRON\ConceptBridgeAI\backend`)

```powershell
.\venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
.\venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
.\venv\Scripts\python.exe -m pytest -v
```
