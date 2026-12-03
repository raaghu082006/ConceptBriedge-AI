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

1. **Study Material Ingestion & Semantic Indexing** — Upload PDFs (`%PDF-` magic-byte & size/page validated), extract cleaned per-page chunks via PyMuPDF, and index vector embeddings (`gemini-embedding-001`) in SQLite.
2. **Grounded Concept Extraction** — Extract concepts, definitions, difficulty levels, key points, source pages, and verbatim source evidence via Gemini (`gemini-3.5-flash-lite`) with JSON repair and grounding validation.
3. **Diagnostic Quiz Generation & Deterministic Evaluation** — Generate grounded MCQs (hiding answer keys prior to submission), score deterministically, prevent duplicate submissions (`409 Conflict`), and track concept mastery.
4. **Adaptive Explanations & Targeted Practice Zone** — Classify gaps (`Critical Gap`, `Needs Revision`, `Improving`, `Strong`), deliver multi-style source-grounded explanations, and generate non-repeating remedial practice sessions.
5. **Document-Grounded AI Learning Assistant** — Maintain scoped conversation memory with Hybrid/Semantic retrieval, citation verification, prompt-injection boundaries, and insufficient-evidence safeguards.
6. **Personalized Study Planner & Learning Analytics** — Schedule prioritized 7-day study plans respecting daily time budgets and preferred weekdays, alongside separated diagnostic vs. practice analytics and CSV export.

---

## Technology Stack

- **REST API Backend:** FastAPI, Uvicorn, Pydantic v2 (`api/`)
- **AI & Embeddings:** Google Gemini via `google-genai` (`gemini-3.5-flash-lite`, `gemini-embedding-001`)
- **Document Processing:** PyMuPDF (`pymupdf`)
- **Storage & Migrations:** SQLite (17 normalized tables, WAL mode, `PRAGMA foreign_keys = ON`)
- **Authentication & Security:** Per-user PBKDF2-HMAC-SHA256 password hashing, HMAC-SHA256 signed expiring Bearer tokens with server-side revocation (`auth_revoked_tokens`), CORS allowlisting, payload caps
- **Built-in Legacy/Demo UI:** Streamlit, Plotly (`backend/app.py`, `backend/pages/`, `backend/components/`)
- **Testing:** `pytest`, FastAPI `TestClient` (`httpx`)
- **Frontend Target:** React (TypeScript / Vite) — ready to connect via REST API under `frontend/` once added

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
│   └── requirements.txt     # Python backend dependencies
├── docs/
│   ├── API_DOCUMENTATION.md         # Complete REST endpoint & schema contract
│   ├── BACKEND_COMPLETION_AUDIT.md  # Phase 1–9 audit & security checklist
│   ├── BACKEND_SETUP.md             # Windows PowerShell setup & run instructions
│   └── INTEGRATION_DOCUMENTATION.md # React ↔ FastAPI integration guide
├── .gitignore               # Secret, venv, DB, build, and runtime artifact exclusions
├── pytest.ini               # Pytest discovery & backend pythonpath configuration
└── README.md                # Root project overview
```

> Note: A separate React `frontend/` folder has not been added to this repository yet; backend REST APIs and CORS defaults (`http://localhost:5173`, `http://localhost:3000`) are ready for integration.

---

## Backend Setup (Windows PowerShell)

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

## Frontend Setup (When `frontend/` Is Added)

```powershell
cd e:\IGNITRON\ConceptBridgeAI\frontend
npm install
npm run dev
```

Point your frontend API client base URL to `http://127.0.0.1:8000` (see [docs/INTEGRATION_DOCUMENTATION.md](file:///e:/IGNITRON/ConceptBridgeAI/docs/INTEGRATION_DOCUMENTATION.md)).

---

## Running Automated Tests

Run the full backend regression suite from the repository root (mocked Gemini, isolated temporary SQLite databases):

```powershell
.\backend\venv\Scripts\python.exe -m pytest -v
```

---

## Additional Documentation

- [Backend Architecture](file:///e:/IGNITRON/ConceptBridgeAI/backend/README.md)
- [Backend Setup Guide](file:///e:/IGNITRON/ConceptBridgeAI/docs/BACKEND_SETUP.md)
- [REST API Contract](file:///e:/IGNITRON/ConceptBridgeAI/docs/API_DOCUMENTATION.md)
- [Frontend Integration Guide](file:///e:/IGNITRON/ConceptBridgeAI/docs/INTEGRATION_DOCUMENTATION.md)
