# ConceptBridge AI — Every Concept Has a Connection

ConceptBridge AI is a human-centred, AI-powered concept-gap detection and personalized learning platform built for **CODERUSH 2026** by **Team NeuroNova**. It runs 100% locally in your existing `.venv` with zero paid APIs and zero invented AI statistics.

## Design System

- **Midnight Teal:** `#142C3A`
- **Warm Sand:** `#D5A66B`
- **Soft Ivory:** `#E8E4D9`
- **Sage Green:** `#78958A`
- **Dark Charcoal:** `#252B2A`
- **Pure White:** `#FFFFFF`

## Key Capabilities

- **3D Opening, Login Success & Logout Animations:** Lightweight CSS/SVG 3D book & knowledge network transitions with Skip controls and `prefers-reduced-motion` support.
- **Secure Local Authentication:** SQLite + `PBKDF2-HMAC-SHA256` (200,000 iterations, random 16-byte salts), revocable Remember Me tokens, and local 6-digit password reset verification.
- **Intelligent Study Reader:** Zoomable PyMuPDF page renderer, page navigation, in-document search, text highlighting, dismissible smart reading suggestions, document-grounded doubt solver, and **English / Kannada / Hindi** explanations.
- **Interactive Concept Map & Diagnostic Recovery:** NetworkX prerequisite graph, document-grounded diagnostic quizzes, ordered learning recovery plans, and real-data learning progress tracking.

## Project Structure

```text
ConceptBridge-AI/
├── .streamlit/config.toml     # Midnight Teal / Soft Ivory / Dark Charcoal theme
├── src/
│   ├── animations.py          # 3D opening, login success & logout thank-you animations
│   ├── auth.py                # Local SQLite auth & learning activity persistence
│   ├── auth_views.py          # Login, Registration & Forgot Password views
│   ├── concept_engine.py      # TF-IDF concept extraction & NetworkX graph
│   ├── pdf_processor.py       # PyMuPDF text extraction
│   ├── quiz_engine.py         # Document-grounded diagnostic quiz & grader
│   ├── reading_assistant.py   # Contextual reader, doubt solver & smart suggestions
│   ├── recovery_engine.py     # Prerequisite-ordered recovery roadmap
│   ├── styles.py              # Editorial CSS & responsive layout rules
│   └── views.py               # Dashboard, Upload, Reader, Map, Quiz, Recovery, Progress, Settings, Profile
├── tests/test_core.py         # Automated backend, auth, reader, and UI tests
├── app.py                     # Main entry point & transition router
└── requirements.txt           # Pinned dependencies from .venv
```

## Run & Test (Windows PowerShell)

```powershell
.venv\Scripts\streamlit.exe run app.py
.venv\Scripts\python.exe -m unittest discover -s tests -v
```
