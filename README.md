# ConceptBridge AI

> *"Bridging the gap between learning and understanding."*

**AI-Powered Concept-Gap Detection and Personalized Learning**

---

## Team & Event Details

- **Team:** NeuroNova
- **Event:** IGNITRON 2K26 — CODERUSH 24-Hour Hackathon
- **Institution:** Bapuji Institute of Engineering and Technology (BIET), Davanagere

---

## Problem Statement

Students frequently struggle with complex academic subjects not because they lack effort, but because unseen foundational **concept gaps** hinder their ability to grasp advanced topics. Traditional study tools and generic AI chatbots deliver one-size-fits-all answers without diagnosing *which* prerequisite concepts a learner actually missed, resulting in fragmented understanding, ineffective revision, and poor retention.

---

## Proposed Solution

**ConceptBridge AI** transforms static study materials (such as lecture PDFs and notes) into an interactive, diagnostic learning workspace. It extracts core concepts and prerequisite dependencies, administers targeted diagnostic quizzes, pinpoints conceptual blind spots, provides tailored multi-level explanations and focused practice problems, and builds an adaptive study plan backed by real-time progress tracking.

---

## Six Core Features

1. **Study Material Ingestion & Concept Extraction** — Upload PDF study materials to automatically extract structured topics, key definitions, and concept relationships.
2. **Diagnostic Quiz Generation & Evaluation** — Generate concept-aligned diagnostic assessments and evaluate learner responses to measure true comprehension.
3. **AI-Powered Concept-Gap Detection** — Analyze quiz performance and conceptual dependencies to pinpoint exact missing prerequisites and weak areas.
4. **Adaptive Explanation Engine & Learning Assistant** — Deliver personalized, clarity-focused explanations tailored to each learner's diagnosed gaps and questions.
5. **Targeted Practice Zone** — Provide custom practice exercises specifically focused on reinforcing weak concepts until mastery is achieved.
6. **Personalized Study Planner & Progress Analytics** — Generate structured study schedules prioritized by gap severity and visualize mastery trends over time.

---

## Technology Stack

- **Frontend / UI:** Streamlit, Plotly
- **Backend / Core Language:** Python 3.11+
- **Document Processing:** PyMuPDF (`pymupdf`)
- **Data & Validation:** Pandas, Pydantic
- **Storage:** SQLite
- **Configuration & Testing:** `python-dotenv`, `pytest`, Pillow

---

## Initial Project Structure

```text
ConceptBridgeAI/
├── .streamlit/
│   └── config.toml
├── app.py
├── requirements.txt
├── README.md
├── .env.example
├── .gitignore
├── config/
│   ├── __init__.py
│   └── settings.py
├── database/
│   ├── __init__.py
│   ├── db.py
│   ├── schema.sql
│   └── operations.py
├── modules/
│   ├── __init__.py
│   ├── pdf_processor.py
│   ├── concept_extractor.py
│   ├── ai_engine.py
│   ├── quiz_generator.py
│   ├── quiz_evaluator.py
│   ├── gap_detector.py
│   ├── explanation_engine.py
│   ├── practice_generator.py
│   ├── study_planner.py
│   └── progress_tracker.py
├── pages/
│   ├── dashboard.py
│   ├── upload_material.py
│   ├── learning_assistant.py
│   ├── diagnostic_quiz.py
│   ├── concept_analysis.py
│   ├── practice_zone.py
│   ├── study_plan.py
│   └── progress.py
├── components/
│   ├── __init__.py
│   ├── sidebar.py
│   ├── header.py
│   ├── metric_cards.py
│   └── charts.py
├── utils/
│   ├── __init__.py
│   ├── helpers.py
│   ├── logger.py
│   ├── validators.py
│   └── session.py
├── assets/
│   └── .gitkeep
├── data/
│   └── .gitkeep
├── uploads/
│   └── .gitkeep
├── logs/
│   └── .gitkeep
└── tests/
    ├── __init__.py
    ├── test_pdf_processor.py
    ├── test_quiz_generator.py
    ├── test_quiz_evaluator.py
    ├── test_gap_detector.py
    ├── test_study_planner.py
    └── test_database.py
```

---

## Setup Instructions

1. **Navigate to the project directory:**
   ```powershell
   cd ConceptBridgeAI
   ```

2. **Activate the Python virtual environment:**
   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

3. **Install dependencies (when ready for development):**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Update `.env` with your `LLM_PROVIDER`, `LLM_API_KEY`, and `LLM_MODEL`.

5. **Run the application (after feature implementation):**
   ```powershell
   streamlit run app.py
   ```

---

## Backend Architecture

ConceptBridge AI separates configuration, logging, database persistence, and future AI/UI layers into independent modules:

- **Configuration (`config/settings.py`)**: Uses `python-dotenv` and `pydantic-settings` to validate runtime configuration, resolve project-relative paths, initialize `data/`, `uploads/`, and `logs/`, and protect sensitive credentials from being logged or required at startup.
- **Logging (`utils/logger.py`)**: Centralized rotating file logger writing to `logs/conceptbridge.log` with `INFO`, `WARNING`, and `ERROR` levels and automatic regex-based credential redaction.
- **Database Layer (`database/`)**:
  - `database/schema.sql`: Declarative SQLite DDL defining 12 normalized tables, foreign keys, `CHECK` constraints, JSON validation checks, and query indexes.
  - `database/db.py`: Connection lifecycle management (`PRAGMA foreign_keys = ON`, WAL mode, busy timeout), atomic `transaction()` context manager with savepoint support, automatic schema initialization, and schema verification.
  - `database/operations.py`: Streamlit-independent CRUD and analytics operations with parameterized SQL queries, input validation, JSON serialization/deserialization, and custom error types (`DatabaseValidationError`, `DatabaseIntegrityError`, `DuplicateRecordError`, `RecordNotFoundError`).

---

## Database Design

The SQLite database (`data/conceptbridge.db`) stores structured learning state across 13 tables while keeping uploaded binary files on disk (`uploads/`) rather than inside the database:

1. `students` — Learner profiles (`id`, `name`, `email`, timestamps).
2. `uploaded_documents` — File metadata, page counts, extraction status, raw/cleaned text, and page-wise JSON.
3. `document_chunks` — Page-grounded text chunks (`chunk_uid`, `start_page`, `end_page`, `char_count`) linked to `uploaded_documents`.
4. `extracted_concepts` — Concepts per document/student with JSON `keywords` and `source_pages`.
5. `quizzes` — Diagnostic quiz headers linked to students and optional source documents.
6. `quiz_questions` — Question bank items with JSON `options`, `correct_answer`, and concept linkage.
7. `quiz_attempts` — Timed quiz sessions (`in_progress`, `submitted`, `abandoned`) and accuracy scores.
8. `student_answers` — Per-question responses unique per `(attempt_id, question_id)`.
9. `concept_performance` — Aggregated per-student, per-concept mastery metrics and status.
10. `practice_sessions` — Targeted practice session summaries per concept.
11. `study_plans` — Personalized study plan headers.
12. `study_plan_activities` — Prioritized study tasks with estimated duration and completion state.
13. `learning_progress` — Chronological activity log for progress analytics.

---

## Database Initialization

The database initializes automatically on first use, or can be initialized manually from the project root:

```powershell
.\venv\Scripts\python.exe -c "from database.db import init_db, verify_schema; init_db(); print(verify_schema())"
```

---

## Configuration & Environment Variables

Copy `.env.example` to `.env` and adjust values as needed:

```powershell
Copy-Item .env.example .env
```

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `ConceptBridge AI` | Display name of the application |
| `APP_ENV` | `development` | Environment (`development`, `testing`, `production`) |
| `DEBUG` | `True` | Enables debug behavior |
| `DATABASE_PATH` | `data/conceptbridge.db` | SQLite database file path |
| `UPLOAD_DIR` | `uploads` | Directory for uploaded study materials |
| `LOG_DIR` | `logs` | Directory for `conceptbridge.log` |
| `MAX_UPLOAD_SIZE_MB` | `25` | Maximum allowed upload size in MB (`1`–`500`) |
| `MAX_PDF_PAGES` | `150` | Maximum allowed PDF page count (`1`–`2000`) |
| `MIN_EXTRACTABLE_CHARS` | `50` | Minimum non-whitespace characters before flagging `requires_ocr` |
| `DEFAULT_CHUNK_SIZE` | `1000` | Default target character count per text chunk |
| `DEFAULT_CHUNK_OVERLAP` | `150` | Default overlapping character window between adjacent chunks |
| `LLM_PROVIDER` | *(unset)* | Optional AI provider name |
| `LLM_API_KEY` | *(unset)* | Optional AI API key (never committed or logged) |
| `LLM_MODEL` | *(unset)* | Optional AI model identifier |
| `API_TIMEOUT_SECONDS` | `30` | Timeout for external AI API requests (`1`–`600`) |

> Missing LLM credentials log a warning and keep AI features disabled without blocking startup or database operations.

---

## Dependency Installation

Activate the virtual environment and install Phase 2 dependencies:

```powershell
cd ConceptBridgeAI
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## PDF Processing Architecture

`modules/pdf_processor.py` provides a Streamlit-independent document ingestion pipeline built on **PyMuPDF** (`fitz`) and **Pydantic**:

- **Supported Document Types:** Standard text-based PDF documents (`.pdf`) verified by both extension and `%PDF-` binary signature.
- **Upload Restrictions:** Enforces configured limits (`MAX_UPLOAD_SIZE_MB`, `MAX_PDF_PAGES`), rejects empty, corrupted, or password-protected PDFs, sanitizes filenames to prevent path traversal, and assigns collision-free timestamps/UUID filenames in `uploads/`.
- **Text Extraction Workflow:**
  1. `validate_pdf()` — Validates extension, size, `%PDF-` header, encryption, and page limits.
  2. `get_pdf_metadata()` — Safely extracts original filename, PDF title/author, page count, file size, creation date, and UTC extraction timestamp.
  3. `extract_pdf_text()` / `extract_page_text()` — Extracts page-wise text in reading order while retaining both original `raw_text` and normalized `text`.
  4. `clean_extracted_text()` — Strips control characters, collapses redundant whitespace/blank lines, removes detectable repeated page headers/footers, and merges soft line wraps while preserving math, code indentation, headings, and numbered lists.
- **Chunking Strategy (`chunk_text()`):** Splits extracted multi-page text into ordered, non-empty chunks (`default_chunk_size=1000`, `default_chunk_overlap=150`) snapping to paragraph, sentence, or word boundaries and preserving exact `start_page` and `end_page` references in `document_chunks`.
- **Scanned PDF Limitations:** PDFs with insufficient extractable text (e.g., scanned image-only PDFs) are flagged with status `requires_ocr` and an explanatory warning. OCR is not supported in Phase 3, and no text is fabricated.

---

## Uploading Study Materials

Launch the Upload Study Material page directly:

```powershell
cd ConceptBridgeAI
.\venv\Scripts\streamlit.exe run pages\upload_material.py
```

1. Select an existing student profile or create one in the sidebar.
2. Upload a `.pdf` file and click **Process & Save PDF**.
3. Inspect processing metrics, PDF metadata, cleaned text, page-wise extraction, generated chunks, and raw text, or safely delete unreferenced documents.

---

## Running Tests

All automated tests use isolated temporary SQLite databases and temporary upload directories so `data/conceptbridge.db` and `uploads/` are never modified during testing.

```powershell
cd ConceptBridgeAI
.\venv\Scripts\python.exe -m pytest -v
```

To run only the PDF processing & integration test suite:

```powershell
.\venv\Scripts\python.exe -m pytest tests/test_pdf_processor.py -v
```

---

## Troubleshooting

- **Missing `.env` file or empty `LLM_API_KEY`:** Application configuration and database layers still start normally using local development defaults.
- **Foreign key violation (`DatabaseIntegrityError` / `RecordNotFoundError`):** Ensure parent records (`student`, `document`, `quiz`, `concept`) exist before inserting child records.
- **Duplicate submission or duplicate email (`DuplicateRecordError`):** Emails must be unique across `students`, and a `quiz_attempt` can only be submitted once.
- **Virtual environment activation blocked in PowerShell:** Run `.\venv\Scripts\python.exe` directly or allow local scripts in the current session with `Set-ExecutionPolicy -Scope Process Bypass`.

---

## Development Roadmap

- **Phase 1 — Project Initialization:** Completed. Workspace structure, configuration, environment setup, and baseline documentation.
- **Phase 2 — Backend Foundation, Database & Configuration:** Completed. Centralized settings, logging, 12-table SQLite schema, CRUD operations, and pytest suite.
- **Phase 3 — PDF Upload, Processing & Text Extraction:** Completed. PyMuPDF validation, metadata extraction, cleaning, chunking, `document_chunks` migration, Streamlit upload UI, and 20 PDF/integration tests.
- **Phase 4 — Concept Extraction & AI Engines:** LLM integration, concept extraction, quiz generation/evaluation, and concept-gap detection.
- **Phase 5 — Adaptive Learning, Study Plans & Dashboard:** Explanation engine, targeted practice zone, study planner, progress charts, and multi-page UI.
- **Phase 6 — Testing & Hackathon Demo Readiness:** Full integration tests, edge-case validation, and demo walkthrough.
