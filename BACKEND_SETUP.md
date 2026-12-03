# ConceptBridge AI — Backend Setup & Running Guide (Windows PowerShell)

**Project Root:** `e:\IGNITRON\ConceptBridgeAI`

---

## 1. Virtual Environment Activation

```powershell
cd e:\IGNITRON\ConceptBridgeAI
.\venv\Scripts\Activate.ps1
```

If creating a fresh environment:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

---

## 2. Dependency Installation

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

---

## 3. Environment Configuration (`.env`)

Copy `.env.example` to `.env` (if `.env` does not yet exist) and set your credentials locally without committing `.env`:

```powershell
Copy-Item .env.example .env
```

Required / supported variables in `.env`:

```ini
APP_NAME=ConceptBridge AI
APP_ENV=development
DEBUG=True

LLM_PROVIDER=google
LLM_API_KEY=<your-gemini-api-key>
LLM_MODEL=gemini-3.5-flash-lite
EMBEDDING_MODEL=gemini-embedding-001

DATABASE_PATH=data/conceptbridge.db

AUTH_SECRET_KEY=<set-a-long-random-secret-key>
AUTH_TOKEN_TTL_MINUTES=720
CORS_ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173
```

> **Note:** In `APP_ENV=production`, `AUTH_SECRET_KEY` (>=16 characters) is mandatory and wildcard `*` CORS origins are rejected.

---

## 4. Database Initialization & Schema Verification

```powershell
.\venv\Scripts\python.exe -c "from database.db import init_db, verify_schema; init_db(); print(verify_schema())"
```

---

## 5. Running the Existing Streamlit Application

```powershell
.\venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
```

Open in browser: `http://127.0.0.1:8501`

---

## 6. Running the FastAPI Backend Server

```powershell
.\venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify health endpoint:

```powershell
Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8000/api/health" | Select-Object -ExpandProperty Content
```

---

## 7. Accessing Swagger / OpenAPI Documentation

With FastAPI running on port `8000`:
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **OpenAPI JSON:** `http://127.0.0.1:8000/openapi.json`

See [API_DOCUMENTATION.md](file:///e:/IGNITRON/ConceptBridgeAI/API_DOCUMENTATION.md) for endpoint contracts and request/response payloads.

---

## 8. Running Automated Tests (Mocked Gemini, Isolated Temp DBs)

Run the complete test suite:

```powershell
.\venv\Scripts\python.exe -m pytest -v
```

Run API integration & security tests specifically:

```powershell
.\venv\Scripts\python.exe -m pytest tests\test_api.py -v
```

---

## 9. Running Live Gemini Acceptance Checks

Live acceptance checks use isolated temporary SQLite databases and `.env` Gemini credentials without modifying `data/conceptbridge.db`. Ensure `.env` has a valid `LLM_API_KEY`, then verify API + Gemini connectivity against a temporary database or run the live API acceptance harness from an isolated test directory.
