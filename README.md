# ConceptBridge AI

> *"Bridging the gap between learning and understanding."*

**AI-Powered Concept-Gap Detection, Diagnostic Assessment, and Personalized Learning**

---

## Team & Event Details

- **Team:** NeuroNova
- **Event:** IGNITRON 2K26 — CODERUSH 24-Hour Hackathon
- **Institution:** Bapuji Institute of Engineering and Technology (BIET), Davanagere

---

## Problem Statement

Students frequently struggle with complex academic subjects not because they lack effort, but because unseen foundational **concept gaps** hinder their ability to grasp advanced topics. Traditional study tools and generic AI chatbots deliver one-size-fits-all answers without diagnosing *which* prerequisite concepts a learner actually missed, resulting in fragmented understanding, ineffective revision, and poor retention.

---

## Core Features

1. **Local Multi-Format Ingestion & Structured Cleaning** — Upload `.pdf`, `.pptx`, `.ppt`, `.png`, `.jpg`/`.jpeg`, `.txt`, and `.md` study materials (`PyMuPDF`, `python-pptx`, optional local LibreOffice `.ppt` conversion, optional local Tesseract OCR fallback for scanned PDFs/images) and generate page/slide-grounded chunks in SQLite with **zero external LLM calls**.
2. **Local Rule-Based Concept Extraction** — Extract concepts, definitions (`is defined as`, `refers to`, `is a/an`, colon definitions), keywords, key points, examples, transparent importance scores, source pages/slides, and verbatim source evidence completely locally (`Local Multi-Format Extraction Active`) via Python, regex patterns, and local NLP heuristics.
3. **Diagnostic Quiz Generation & Deterministic Evaluation** — Generate grounded MCQs in the student's chosen language (hiding answer keys prior to submission), score deterministically, prevent duplicate submissions (`409 Conflict`), and track concept mastery.
4. **Adaptive Explanations, Multilingual Onboarding & Voice AI Tutor** — Require student language onboarding (`English`, `Hindi`, `Kannada`), persist preferences in SQLite, deliver multi-style source-grounded explanations (`PUT /api/auth/language`, `POST /api/concepts/{id}/explain`), classify gaps, and provide Web Speech Voice recognition/synthesis (`en-IN`, `hi-IN`, `kn-IN`) alongside the Document-Grounded AI Assistant.
5. **Interactive 3D Obsidian Workspace & Learning Analytics** — Explore Midnight Charcoal + Cool Steel Three.js 3D knowledge graphs & mastery cores, manage subjects/chapters/materials (`DELETE /api/subjects/{id}/materials/{mid}`), track live streaks/weekly charts (`GET /api/dashboard/metrics`), and reschedule revisions (`POST /api/revision/reschedule`).
6. **Personalized Study Planner & Analytics** — Schedule prioritized 7-day study plans respecting daily time budgets and preferred weekdays, alongside separated diagnostic vs. practice D3 analytics and CSV export.

---

## Technology Stack

- **Frontend Web App:** React 19, TypeScript, Vite, Tailwind CSS v4, Three.js / `@react-three/fiber`, Motion, D3 (`frontend/`)
- **REST API Backend:** FastAPI, Uvicorn, Pydantic v2 (`backend/api/`)
- **AI Tutor & Assessments:** Google Gemini via `google-genai` (`gemini-3.5-flash-lite`, `gemini-embedding-001`)
- **Local Document & Concept Extraction:** PyMuPDF (`pymupdf`), PowerPoint (`python-pptx`), rule-based Python/regex/NLTK pipeline (`multi_format_extractor.py`, `rule_concept_extractor.py`), optional local Tesseract OCR (`pytesseract` + `Pillow`), and optional LibreOffice `.ppt` conversion
- **Storage & Migrations:** SQLite (`24` normalized tables, WAL mode, `PRAGMA foreign_keys = ON`)
- **Authentication & Security:** Per-user PBKDF2-HMAC-SHA256 password hashing, HMAC-SHA256 signed expiring Bearer tokens & HttpOnly `cb_session` cookies with CSRF check and server-side revocation (`auth_revoked_tokens`), CORS allowlisting
- **Legacy/Demo Python UI:** Streamlit, Plotly (`backend/app.py`, `backend/pages/`, `backend/components/`)
- **Testing:** `pytest`, FastAPI `TestClient` (`httpx`), `tsx --test` (`node:test`)

---

## Repository Structure

```text
ConceptBridgeAI/
├── backend/
│   ├── api/                 # FastAPI app, dependencies, middleware, schemas, and route modules
│   ├── assets/              # Static backend assets
│   ├── components/          # Reusable Streamlit UI components
│   ├── config/              # Pydantic Settings & environment validation
│   ├── data/                # SQLite runtime folder (.gitkeep tracked; *.db ignored)
│   ├── database/            # schema.sql, SQLite initialization/migrations, atomic CRUD operations
│   ├── logs/                # Rotating log files (.gitkeep tracked; *.log ignored)
│   ├── modules/             # Core AI, PDF, auth, quiz, practice, analytics, planner, and chat logic
│   ├── pages/               # Multi-page Streamlit UI modules
│   ├── prompts/             # Versioned Gemini prompt templates
│   ├── tests/               # Automated pytest suite (unit, DB, Streamlit, and FastAPI tests)
│   ├── uploads/             # Uploaded PDF storage (.gitkeep tracked; PDFs ignored)
│   ├── utils/               # Redacting logger, validators, helpers, session utilities
│   ├── .streamlit/          # Streamlit theme & server configuration
│   ├── .env.example         # Placeholder environment template (never commit real .env)
│   ├── __init__.py          # Package initializer supporting root & backend execution
│   ├── app.py               # Streamlit entrypoint
│   ├── README.md            # Detailed backend architecture guide
│   └── requirements.txt     # Backend dependencies
├── frontend/
│   ├── src/
│   │   ├── components/      # React views, modals, analytics sub-dashboard, and Three.js 3D scenes
│   │   ├── data/            # Subject catalog and reference data
│   │   ├── types/           # TypeScript domain definitions (learning.ts)
│   │   ├── utils/           # FastAPI apiClient, learningEngine, revisionPlanner, charts, uiPreferences
│   │   ├── App.tsx          # Main React workspace router & state coordinator
│   │   ├── main.tsx         # React entrypoint
│   │   └── index.css        # Tailwind v4 & dark/light theme styles
│   ├── .env.example         # Frontend VITE_API_BASE_URL placeholder
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts       # Vite dev server (port 5173) with /api proxy -> FastAPI port 8000
├── docs/
│   ├── API_DOCUMENTATION.md         # Complete REST endpoint & schema contract
│   ├── BACKEND_COMPLETION_AUDIT.md  # Phase 1–9 audit & security checklist
│   ├── BACKEND_SETUP.md             # Windows PowerShell setup & run instructions
│   └── INTEGRATION_DOCUMENTATION.md # React ↔ FastAPI integration guide
├── .gitignore               # Secret, venv, DB, build, and runtime artifact exclusions
├── pytest.ini               # Pytest discovery & backend pythonpath configuration
└── README.md                # Root project overview
```

## Integrated Full-Stack Setup (Backend + Frontend)

```powershell
cd e:\IGNITRON\ConceptBridgeAI

# 1. Create and activate the backend virtual environment
python -m venv backend\venv
.\backend\venv\Scripts\Activate.ps1

# 2. Install backend dependencies
pip install -r backend\requirements.txt

# 3. Create backend/.env from template and configure LLM_API_KEY + AUTH_SECRET_KEY
Copy-Item backend\.env.example backend\.env
```

### Environment Variables (`backend/.env`)

- `LLM_PROVIDER=google`
- `LLM_API_KEY=<your-gemini-api-key>`
- `LLM_MODEL=gemini-3.5-flash-lite`
- `EMBEDDING_MODEL=gemini-embedding-001`
- `DATABASE_PATH=data/conceptbridge.db` (resolved automatically relative to `backend/`)
- `AUTH_SECRET_KEY=<random-secret-at-least-16-chars>` (required when `APP_ENV=production`)
- `CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173`

### Initialize Database

```powershell
.\backend\venv\Scripts\python.exe -c "from backend.database.db import init_db, verify_schema; init_db(); print(verify_schema())"
```

---

## Running the Backend

### Option 1: FastAPI REST Server (Recommended for Frontend Integration)

```powershell
.\backend\venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --reload
```

- **Health Check:** `http://127.0.0.1:8000/api/health`
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **OpenAPI JSON:** `http://127.0.0.1:8000/openapi.json`

### Option 2: Streamlit Web Interface

```powershell
.\backend\venv\Scripts\python.exe -m streamlit run backend\app.py --server.port 8501
```

---

## Frontend Setup (`frontend/`)

```powershell
cd e:\IGNITRON\ConceptBridgeAI\frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser. Vite proxies `/api/*` requests cleanly to FastAPI on `http://127.0.0.1:8000` (or configure `VITE_API_BASE_URL=http://127.0.0.1:8000` in `frontend/.env`). See [docs/INTEGRATION_DOCUMENTATION.md](file:///e:/IGNITRON/ConceptBridgeAI/docs/INTEGRATION_DOCUMENTATION.md).

---

## Running Automated Tests

Run backend regression tests (`pytest -v`) and frontend unit/lint/build checks:

```powershell
# Backend tests (from repository root)
.\backend\venv\Scripts\python.exe -m pytest -v

# Frontend lint, unit tests, and production build
cd e:\IGNITRON\ConceptBridgeAI\frontend
npm run lint
npm test
npm run build
```

---

## Additional Documentation

- [Backend Architecture](file:///e:/IGNITRON/ConceptBridgeAI/backend/README.md)
- [Backend Setup Guide](file:///e:/IGNITRON/ConceptBridgeAI/docs/BACKEND_SETUP.md)
- [REST API Contract](file:///e:/IGNITRON/ConceptBridgeAI/docs/API_DOCUMENTATION.md)
- [Frontend Integration Guide](file:///e:/IGNITRON/ConceptBridgeAI/docs/INTEGRATION_DOCUMENTATION.md)
