# ConceptBridge AI — Backend Setup & Running Guide (Windows PowerShell)

**Repository Root:** `e:\IGNITRON\ConceptBridgeAI`  
**Backend Root:** `e:\IGNITRON\ConceptBridgeAI\backend`

---

## 1. Virtual Environment Setup

From the repository root:

```powershell
cd e:\IGNITRON\ConceptBridgeAI
python -m venv backend\venv
.\backend\venv\Scripts\Activate.ps1
```

---

## 2. Dependency Installation

```powershell
.\backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

---

## 3. Environment Configuration (`backend\.env`)

Copy `backend\.env.example` to `backend\.env` (never commit `.env` to Git):

```powershell
Copy-Item backend\.env.example backend\.env
```

Supported variables in `backend\.env`:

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

> **Note:** In `APP_ENV=production`, `AUTH_SECRET_KEY` (>= 16 characters) is mandatory and wildcard `*` CORS origins are rejected.

---

## 4. Database Initialization & Schema Verification

```powershell
.\backend\venv\Scripts\python.exe -c "from backend.database.db import init_db, verify_schema; init_db(); print(verify_schema())"
```

Expected: `is_valid: True` with `17` tables initialized in `backend/data/conceptbridge.db`.

---

## 5. Running the FastAPI Backend Server

From repository root:

```powershell
.\backend\venv\Scripts\python.exe -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 --reload
```

Or from inside `backend\`:

```powershell
cd backend
.\venv\Scripts\python.exe -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify health endpoint:

```powershell
.\backend\venv\Scripts\python.exe -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/health').read().decode())"
```

---

## 6. Running the Streamlit Application

```powershell
.\backend\venv\Scripts\python.exe -m streamlit run backend\app.py --server.port 8501
```

Open in browser: `http://127.0.0.1:8501`

---

## 7. Accessing Swagger / OpenAPI Documentation

With FastAPI running on port `8000`:
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **OpenAPI JSON:** `http://127.0.0.1:8000/openapi.json`

See [API_DOCUMENTATION.md](file:///e:/IGNITRON/ConceptBridgeAI/docs/API_DOCUMENTATION.md) and [INTEGRATION_DOCUMENTATION.md](file:///e:/IGNITRON/ConceptBridgeAI/docs/INTEGRATION_DOCUMENTATION.md) for payload contracts.

---

## 8. Running Automated Tests (Mocked Gemini, Isolated Temp DBs)

From repository root:

```powershell
.\backend\venv\Scripts\python.exe -m pytest -v
```

Run API integration & security tests specifically:

```powershell
.\backend\venv\Scripts\python.exe -m pytest backend\tests\test_api.py -v
```
