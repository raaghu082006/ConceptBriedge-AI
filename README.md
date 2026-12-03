 # ConceptBridge AI
### Every Concept Has a Connection

**AI-Powered Concept-Gap Detection, Diagnostic Assessment, and Personalized Learning**

**Team:** NeuroNova
**Event:** IGNITRON 2K26 — CODERUSH 24-Hour Hackathon
**Institution:** Bapuji Institute of Technology and Engineering (BIET), Davanagere

---

## 1. Project Overview

ConceptBridge AI is an AI-powered learning platform designed to identify students' foundational concept gaps and provide personalized learning support.

It combines a learning interface with a FastAPI backend to support document-based learning, diagnostic assessments, adaptive explanations, and personalized study plans.

## 2. Frontend Features

- **Interactive UI:** Dashboard, login, registration, and navigation experiences.
- **Secure Authentication:** Local SQLite authentication using PBKDF2-HMAC-SHA256.
- **Intelligent Study Reader:** PDF rendering, zoom, page navigation, search, and highlighting.
- **Multilingual Learning:** English, Kannada, and Hindi explanations.
- **Concept Map:** Visualize prerequisite concepts and their relationships.
- **Diagnostic Recovery:** Identify learning gaps and provide structured recovery plans.
- **Learning Progress:** Track student learning activities and progress.

## 3. Backend Features

- **Study Material Ingestion:** PDF validation, text extraction, and semantic indexing.
- **Grounded Concept Extraction:** Extract concepts, definitions, difficulty levels, and source evidence.
- **Diagnostic Assessment:** Generate MCQs and evaluate submissions.
- **Adaptive Learning:** Classify concept gaps and generate targeted practice.
- **AI Learning Assistant:** Document-grounded answers with retrieval and citation verification.
- **Personalized Study Planner:** Generate prioritized study schedules and learning analytics.

## 4. Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | Streamlit, Python, CSS, SVG |
| Backend | FastAPI, Uvicorn, Pydantic v2 |
| AI | Google Gemini, google-genai |
| Embeddings | gemini-embedding-001 |
| Document Processing | PyMuPDF |
| Database | SQLite |
| Concept Mapping | NetworkX |
| Authentication | PBKDF2-HMAC-SHA256 |
| Testing | pytest, unittest, FastAPI TestClient |

## 5. Repository Structure

```text
ConceptBridge-AI/
├── backend/
│   ├── api/                 # FastAPI application and routes
│   ├── assets/
│   ├── components/
│   ├── config/
│   ├── data/
│   ├── database/
│   ├── logs/
│   ├── modules/
│   ├── pages/
│   ├── prompts/
│   ├── tests/
│   ├── uploads/
│   ├── utils/
│   ├── .streamlit/
│   ├── .env.example
│   ├── app.py
│   ├── README.md
│   └── requirements.txt
├── docs/
│   ├── API_DOCUMENTATION.md
│   ├── BACKEND_COMPLETION_AUDIT.md
│   ├── BACKEND_SETUP.md
│   └── INTEGRATION_DOCUMENTATION.md
├── src/                     # Frontend modules
├── tests/                   # Frontend tests
├── .streamlit/              # Frontend configuration
├── app.py                   # Frontend entry point
├── requirements.txt         # Frontend dependencies
├── pytest.ini
├── .gitignore
└── README.md
```

## 6. Running the Backend

Open PowerShell at the repository root.

```powershell
python -m venv backend\venv
.\backend\venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env
```

Configure the required environment variables in `backend/.env`, including your Gemini API key and authentication secret.

Initialize the database:

```powershell
python -c "from backend.database.db import init_db, verify_schema; init_db(); print(verify_schema())"
```

Start the FastAPI server:

```powershell
python -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --reload
```

Useful endpoints:

- Health: `http://127.0.0.1:8000/api/health`
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## 7. Running the Frontend

Install the frontend dependencies in the project environment and run:

```powershell
.venv\Scripts\streamlit.exe run app.py
```

If using Python directly:

```powershell
python -m streamlit run app.py
```

## 8. Running Tests

Backend tests:

```powershell
python -m pytest backend/tests -v
```

Frontend tests:

```powershell
python -m unittest discover -s tests -v
```

## 9. Documentation

- Backend architecture: `backend/README.md`
- Backend setup: `docs/BACKEND_SETUP.md`
- REST API contract: `docs/API_DOCUMENTATION.md`
- Frontend and backend integration: `docs/INTEGRATION_DOCUMENTATION.md`
- Backend completion audit: `docs/BACKEND_COMPLETION_AUDIT.md`

---

**ConceptBridge AI — Bridging the gap between learning and understanding.**