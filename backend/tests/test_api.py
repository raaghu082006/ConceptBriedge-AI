"""Comprehensive automated FastAPI REST API, security, isolation, and integration tests."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
import pymupdf as fitz

from api.dependencies import get_ai_engine
from api.main import create_app
from config.settings import Settings
from database.db import init_db, verify_schema
from database.operations import create_student, get_student_study_plans
from modules.ai_engine import (
    AIAuthenticationError,
    AINetworkError,
    AIRateLimitError,
    GeminiAIEngine,
)
from modules.auth import create_access_token


def _make_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 540, 780),
        (
            "Binary Search locates values inside a sorted array by inspecting the middle element "
            "and halving the search interval each step for O(log n) worst-case runtime complexity.\n\n"
            "Recursion solves problems by breaking them into smaller self-similar subproblems until a base case."
        ),
        fontsize=11,
    )
    raw = doc.tobytes()
    doc.close()
    return raw


class _FakeAPIModels:
    def __init__(self, *, error_mode: str | None = None) -> None:
        self.error_mode = error_mode

    def embed_content(self, *, model: str, contents, config=None):
        if self.error_mode == "network":
            raise AINetworkError("Simulated network outage")
        texts = [contents] if isinstance(contents, str) else list(contents)
        vectors = []
        for t in texts:
            low = str(t).lower()
            v0 = 1.0 if any(k in low for k in ("binary search", "halving", "logarithm", "sorted")) else 0.05
            v1 = 1.0 if any(k in low for k in ("recursion", "base case", "subproblem")) else 0.05
            vectors.append(SimpleNamespace(values=[v0, v1, 0.05, 0.05]))
        return SimpleNamespace(embeddings=vectors)

    def generate_content(self, *, model: str, contents, config=None):
        if self.error_mode == "auth":
            raise AIAuthenticationError("401 invalid API key")
        if self.error_mode == "rate":
            raise AIRateLimitError("429 quota exceeded")
        if self.error_mode == "network":
            raise AINetworkError("503 service unavailable")

        prompt = str(contents)
        # Concept extraction response
        if '"concepts"' in prompt:
            payload = {
                "concepts": [
                    {
                        "name": "Binary Search",
                        "definition": "Sorted array search halving the search interval each step.",
                        "explanation": "Inspects the midpoint and eliminates half the remaining elements.",
                        "importance": "Achieves O(log n) lookup performance.",
                        "difficulty": "Beginner",
                        "key_points": ["Requires sorted array", "O(log n) complexity"],
                        "examples": ["Dictionary lookup"],
                        "keywords": ["binary search", "sorted", "midpoint", "logarithmic"],
                        "source_pages": [1],
                        "related_concepts": ["Recursion"],
                        "confidence": 0.95,
                        "source_evidence": [
                            "Binary Search locates values inside a sorted array by inspecting the middle element"
                        ],
                    },
                    {
                        "name": "Recursion",
                        "definition": "Problem-solving technique reducing problems to smaller self-similar calls.",
                        "explanation": "Continues recursive calls until reaching a terminating base case.",
                        "importance": "Foundational divide-and-conquer tool.",
                        "difficulty": "Intermediate",
                        "key_points": ["Base case required", "Self-similar calls"],
                        "examples": ["Recursive binary search"],
                        "keywords": ["recursion", "base case", "subproblems"],
                        "source_pages": [1],
                        "related_concepts": ["Binary Search"],
                        "confidence": 0.92,
                        "source_evidence": [
                            "Recursion solves problems by breaking them into smaller self-similar subproblems"
                        ],
                    },
                ]
            }
            return SimpleNamespace(text=json.dumps(payload))

        # Quiz or practice question generation
        if '"questions"' in prompt:
            is_practice = "PRACTICE PARAMETERS:" in prompt
            if is_practice:
                payload = {
                    "questions": [
                        {
                            "concept_id": 1,
                            "concept_name": "Binary Search",
                            "question_text": "Why must an array be sorted before applying Binary Search?",
                            "question_type": "mcq",
                            "options": [
                                "Halving depends on ordered comparison at the midpoint",
                                "Unsorted arrays always require recursion",
                                "Sorted arrays double memory locality",
                                "Middle elements only exist in sorted lists",
                            ],
                            "correct_answer": "Halving depends on ordered comparison at the midpoint",
                            "explanation": "Sorted ordering lets midpoint comparison discard half the array.",
                            "difficulty": "Beginner",
                            "source_pages": [1],
                            "source_evidence": [
                                "Sorted array search halving the search interval each step."
                            ],
                            "confidence": 0.95,
                        },
                        {
                            "concept_id": 1,
                            "concept_name": "Binary Search",
                            "question_text": "How much of the remaining interval does Binary Search discard on each step?",
                            "question_type": "mcq",
                            "options": ["Half", "One element", "Three quarters", "All elements"],
                            "correct_answer": "Half",
                            "explanation": "Each comparison eliminates half the remaining elements.",
                            "difficulty": "Beginner",
                            "source_pages": [1],
                            "source_evidence": [
                                "Inspects the midpoint and eliminates half the remaining elements."
                            ],
                            "confidence": 0.94,
                        },
                        {
                            "concept_id": 1,
                            "concept_name": "Binary Search",
                            "question_text": "What worst-case growth rate describes Binary Search lookup performance?",
                            "question_type": "mcq",
                            "options": ["O(log n)", "O(n)", "O(n log n)", "O(n^2)"],
                            "correct_answer": "O(log n)",
                            "explanation": "Halving repeatedly yields O(log n) lookup performance.",
                            "difficulty": "Beginner",
                            "source_pages": [1],
                            "source_evidence": [
                                "Achieves O(log n) lookup performance."
                            ],
                            "confidence": 0.93,
                        },
                    ]
                }
            else:
                payload = {
                    "questions": [
                        {
                            "concept_id": 1,
                            "concept_name": "Binary Search",
                            "question_text": "What is the worst-case runtime of Binary Search?",
                            "question_type": "mcq",
                            "options": ["O(log n)", "O(n)", "O(n^2)", "O(1)"],
                            "correct_answer": "O(log n)",
                            "explanation": "Binary Search halves the interval each comparison.",
                            "difficulty": "Beginner",
                            "source_pages": [1],
                            "source_evidence": [
                                "Binary Search locates values inside a sorted array by inspecting the middle element"
                            ],
                            "confidence": 0.95,
                        },
                        {
                            "concept_id": 1,
                            "concept_name": "Binary Search",
                            "question_text": "What property must the input array satisfy for Binary Search?",
                            "question_type": "mcq",
                            "options": ["Sorted order", "Random shuffling", "Circular linking", "Duplicate-free only"],
                            "correct_answer": "Sorted order",
                            "explanation": "Midpoint elimination only holds on sorted arrays.",
                            "difficulty": "Beginner",
                            "source_pages": [1],
                            "source_evidence": [
                                "Binary Search locates values inside a sorted array by inspecting the middle element"
                            ],
                            "confidence": 0.93,
                        },
                        {
                            "concept_id": 2,
                            "concept_name": "Recursion",
                            "question_text": "What prevents infinite calls in Recursion?",
                            "question_type": "mcq",
                            "options": ["Base case", "Hash table", "Loop counter", "Buffer size"],
                            "correct_answer": "Base case",
                            "explanation": "Recursion terminates cleanly at a base case.",
                            "difficulty": "Intermediate",
                            "source_pages": [1],
                            "source_evidence": [
                                "Recursion solves problems by breaking them into smaller self-similar subproblems"
                            ],
                            "confidence": 0.92,
                        },
                        {
                            "concept_id": 1,
                            "concept_name": "Binary Search",
                            "question_text": "Which element does Binary Search inspect at each iteration?",
                            "question_type": "mcq",
                            "options": ["Middle element", "First element only", "Last element always", "Random index"],
                            "correct_answer": "Middle element",
                            "explanation": "Comparing against the midpoint discards half the array.",
                            "difficulty": "Beginner",
                            "source_pages": [1],
                            "source_evidence": [
                                "Binary Search locates values inside a sorted array by inspecting the middle element"
                            ],
                            "confidence": 0.94,
                        },
                        {
                            "concept_id": 2,
                            "concept_name": "Recursion",
                            "question_text": "How does Recursion simplify a larger problem?",
                            "question_type": "mcq",
                            "options": [
                                "Smaller self-similar subproblems",
                                "External sorting on disk",
                                "Hashing all inputs",
                                "Eliminating stack frames",
                            ],
                            "correct_answer": "Smaller self-similar subproblems",
                            "explanation": "Each recursive step operates on a smaller self-similar instance.",
                            "difficulty": "Intermediate",
                            "source_pages": [1],
                            "source_evidence": [
                                "Recursion solves problems by breaking them into smaller self-similar subproblems"
                            ],
                            "confidence": 0.91,
                        },
                    ]
                }
            return SimpleNamespace(text=json.dumps(payload))

        # Adaptive concept explanation
        if '"step_by_step_points"' in prompt and '"grounded_evidence"' in prompt:
            payload = {
                "summary": "Binary Search cuts a sorted search space in half each comparison.",
                "explanation": "Check the midpoint element and recursively or iteratively narrow to the matching half.",
                "step_by_step_points": ["Find midpoint", "Compare target", "Discard irrelevant half"],
                "example_or_analogy": "Looking up a word in a dictionary by opening the middle.",
                "key_takeaways": ["Requires sorted order", "Runs in O(log n)"],
                "source_pages": [1],
                "grounded_evidence": [
                    "Binary Search locates values inside a sorted array by inspecting the middle element"
                ],
            }
            return SimpleNamespace(text=json.dumps(payload))

        # Learning assistant JSON
        if '"cited_chunk_ids"' in prompt:
            # Extract first chunk_id cleanly from prompt if present
            chunk_ids = []
            if '"chunk_id": "' in prompt:
                chunk_ids = [prompt.split('"chunk_id": "', 1)[1].split('"', 1)[0]]
            payload = {
                "insufficient_evidence": not bool(chunk_ids),
                "answer": (
                    "Binary Search checks the middle element of a sorted array to eliminate half the space each step."
                    if chunk_ids
                    else "Your uploaded study materials do not contain sufficient information for this query."
                ),
                "step_by_step_points": ["Inspect midpoint", "Eliminate half"] if chunk_ids else [],
                "example": "Finding a sorted contact in O(log n) steps." if chunk_ids else "",
                "general_context_note": "",
                "cited_chunk_ids": chunk_ids,
                "supporting_excerpts": (
                    ["Binary Search locates values inside a sorted array by inspecting the middle element"]
                    if chunk_ids
                    else []
                ),
                "follow_up_suggestions": ["Why must the array be sorted?"] if chunk_ids else [],
            }
            return SimpleNamespace(text=json.dumps(payload))

        return SimpleNamespace(text="{}")


def _build_test_client(tmp_path: Path, *, error_mode: str | None = None) -> tuple[TestClient, Settings, _FakeAPIModels]:
    settings = Settings(
        app_env="testing",
        database_path=tmp_path / "api_test.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key="AIzaMockApiSecretKeyDoNotLeak777",
        llm_model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        auth_secret_key="test-signing-secret-key-at-least-32-chars",
        auth_token_ttl_minutes=60,
        cors_allowed_origins=["http://localhost:5173", "http://127.0.0.1:3000"],
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
    )
    fake_models = _FakeAPIModels(error_mode=error_mode)
    fake_engine = GeminiAIEngine(settings=settings, client=SimpleNamespace(models=fake_models))
    app = create_app(settings_provider=lambda: settings)
    app.dependency_overrides[get_ai_engine] = lambda: fake_engine
    return TestClient(app), settings, fake_models


def test_health_docs_cors_auth_and_token_security(tmp_path: Path) -> None:
    client, settings, _ = _build_test_client(tmp_path)

    # Health & OpenAPI docs
    health = client.get("/api/health")
    assert health.status_code == 200
    h_json = health.json()
    assert h_json["status"] == "ok"
    assert h_json["database_valid"] is True
    assert h_json["tables_count"] == 17
    assert "AIza" not in health.text
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"

    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    assert client.get("/openapi.json").status_code == 200

    # CORS allows configured local dev origin and omits unconfigured origins
    cors_ok = client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_ok.headers.get("access-control-allow-origin") == "http://localhost:5173"

    cors_blocked = client.options(
        "/api/health",
        headers={
            "Origin": "https://untrusted.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert cors_blocked.headers.get("access-control-allow-origin") is None

    # Protected route requires token
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/dashboard/overview").status_code == 401

    # Weak password rejected cleanly
    weak = client.post(
        "/api/auth/register",
        json={"name": "Alice", "email": "alice@example.com", "password": "short"},
    )
    assert weak.status_code == 422

    # Valid registration
    reg = client.post(
        "/api/auth/register",
        json={"name": "Alice", "email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    assert "password_hash" not in reg.text
    token = reg_data["access_token"]
    assert reg_data["student"]["email"] == "alice@example.com"

    # Duplicate registration rejected (409 Conflict)
    dup = client.post(
        "/api/auth/register",
        json={"name": "Alice 2", "email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert dup.status_code == 409

    # Login with bad credentials rejected (401)
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Valid login + /me
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert ok_login.status_code == 200
    login_token = ok_login.json()["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login_token}"})
    assert me.status_code == 200
    assert me.json()["name"] == "Alice"
    assert "password_hash" not in me.text

    # Tampered & expired tokens rejected
    tampered = login_token[:-4] + "XXXX"
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    expired_token, _ = create_access_token(
        reg_data["student"], ttl_minutes=-5, settings=settings
    )
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code == 401

    # Logout revokes token server-side
    logout_res = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {login_token}"})
    assert logout_res.status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {login_token}"}).status_code == 401


def test_full_end_to_end_api_workflow_and_cross_student_isolation(tmp_path: Path) -> None:
    client, _, _ = _build_test_client(tmp_path)

    # Register Alice and Bob
    r_a = client.post(
        "/api/auth/register",
        json={"name": "Alice", "email": "alice@study.edu", "password": "AlicePassword123"},
    )
    r_b = client.post(
        "/api/auth/register",
        json={"name": "Bob", "email": "bob@study.edu", "password": "BobPassword123"},
    )
    h_a = {"Authorization": f"Bearer {r_a.json()['access_token']}"}
    h_b = {"Authorization": f"Bearer {r_b.json()['access_token']}"}

    # Upload validation: reject non-PDF
    bad_up = client.post(
        "/api/documents/upload",
        headers=h_a,
        files={"file": ("notes.txt", b"not a pdf", "text/plain")},
    )
    assert bad_up.status_code in (400, 415)

    # Upload valid PDF as Alice
    up = client.post(
        "/api/documents/upload",
        headers=h_a,
        files={"file": ("../../evil/cs_guide.pdf", _make_pdf_bytes(), "application/pdf")},
    )
    assert up.status_code == 201
    doc_id = up.json()["document_id"]
    assert up.json()["status"] == "completed"
    assert up.json()["chunk_count"] >= 1

    # Process document: extract concepts + index embeddings
    proc = client.post(
        f"/api/documents/{doc_id}/process",
        headers=h_a,
        json={"extract_concepts": True, "index_embeddings": True},
    )
    assert proc.status_code == 200
    p_data = proc.json()
    assert p_data["concepts_saved"] >= 2
    assert p_data["embedding_newly_indexed"] >= 1

    # Bob cannot access, process, or delete Alice's document (IDOR protection)
    assert client.get(f"/api/documents/{doc_id}", headers=h_b).status_code == 403
    assert client.post(f"/api/documents/{doc_id}/process", headers=h_b, json={}).status_code == 403
    assert client.delete(f"/api/documents/{doc_id}", headers=h_b).status_code == 403
    assert client.get("/api/documents", headers=h_b).json() == []

    # Concepts & Adaptive Explanation
    concepts = client.get("/api/concepts", headers=h_a, params={"document_id": doc_id}).json()
    assert len(concepts) >= 2
    c0_id = concepts[0]["id"]
    assert client.get(f"/api/concepts/{c0_id}", headers=h_b).status_code == 403
    assert client.post(f"/api/concepts/{c0_id}/explain", headers=h_b, json={"style": "Beginner"}).status_code == 403

    exp_res = client.post(
        f"/api/concepts/{c0_id}/explain",
        headers=h_a,
        json={"style": "Beginner", "target_difficulty": "Beginner"},
    )
    assert exp_res.status_code == 200
    assert exp_res.json()["source_pages"] == [1]

    # Quiz generation (answers MUST be hidden!) & submission
    q_gen = client.post(
        "/api/quizzes/generate",
        headers=h_a,
        json={"document_id": doc_id, "question_count": 5, "difficulty": "Mixed"},
    )
    assert q_gen.status_code == 201
    quiz_data = q_gen.json()
    quiz_id = quiz_data["id"]
    assert "correct_answer" not in q_gen.text
    assert "explanation" not in q_gen.text

    q_get = client.get(f"/api/quizzes/{quiz_id}", headers=h_a)
    assert q_get.status_code == 200
    assert "correct_answer" not in q_get.text
    assert client.get(f"/api/quizzes/{quiz_id}", headers=h_b).status_code == 403

    # Submit quiz with all 5 answers ("O(log n)" etc. matching first option)
    answers_map = {str(q["id"]): q["options"][0] for q in quiz_data["questions"]}
    sub = client.post(
        f"/api/quizzes/{quiz_id}/submit",
        headers=h_a,
        json={"answers": answers_map},
    )
    assert sub.status_code == 200
    assert sub.json()["score_percentage"] == 100.0

    # Duplicate submission blocked with 409 Conflict!
    dup_sub = client.post(
        f"/api/quizzes/{quiz_id}/submit",
        headers=h_a,
        json={"answers": answers_map},
    )
    assert dup_sub.status_code == 409

    res_get = client.get(f"/api/quizzes/{quiz_id}/results", headers=h_a)
    assert res_get.status_code == 200
    assert res_get.json()["correct_answers"] == 5
    assert client.get(f"/api/quizzes/{quiz_id}/results", headers=h_b).status_code == 403

    # Practice session generate (answers hidden) -> submit -> duplicate blocked -> history
    p_gen = client.post(
        "/api/practice/generate",
        headers=h_a,
        json={"concept_id": c0_id, "question_count": 3},
    )
    assert p_gen.status_code == 201
    p_json = p_gen.json()
    sess_id = p_json["session_id"]
    assert "correct_answer" not in p_gen.text

    assert client.post(
        f"/api/practice/{sess_id}/submit", headers=h_b, json={"answers": {"0": "O(log n)"}}
    ).status_code == 403

    p_ans = {str(q["question_index"]): q["options"][0] for q in p_json["questions"]}
    p_sub = client.post(
        f"/api/practice/{sess_id}/submit",
        headers=h_a,
        json={"answers": p_ans},
    )
    assert p_sub.status_code == 200
    assert p_sub.json()["accuracy"] == 100.0
    assert client.post(
        f"/api/practice/{sess_id}/submit", headers=h_a, json={"answers": p_ans}
    ).status_code == 409
    assert len(client.get("/api/practice/history", headers=h_a).json()) == 1

    # Dashboard & Analytics & CSV export
    dash = client.get("/api/dashboard/overview", headers=h_a)
    assert dash.status_code == 200
    assert dash.json()["document_count"] == 1
    assert dash.json()["diagnostic_quiz_accuracy"] == 100.0
    assert dash.json()["practice_accuracy"] == 100.0

    an_ov = client.get("/api/analytics/overview", headers=h_a, params={"date_range": "7d"})
    assert an_ov.status_code == 200
    assert an_ov.json()["overview"]["total_quizzes_attempted"] == 1
    assert client.get("/api/analytics/trends", headers=h_a).status_code == 200
    assert client.get("/api/analytics/concepts", headers=h_a).status_code == 200
    assert client.get("/api/analytics/study-plans", headers=h_a).status_code == 200

    csv_resp = client.get("/api/analytics/export", headers=h_a)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    csv_rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert csv_rows[0] == ["Section", "Item", "Metric", "Value", "Details"]
    assert "Binary Search" in csv_resp.text

    # Learning Assistant conversations & synonym chat & IDOR isolation
    c_new = client.post(
        "/api/chat/conversations",
        headers=h_a,
        json={"title": "CS Chat", "document_id": doc_id},
    )
    assert c_new.status_code == 201
    conv_id = c_new.json()["id"]

    msg_res = client.post(
        f"/api/chat/conversations/{conv_id}/messages",
        headers=h_a,
        json={
            "question": "Which algorithm relies on halving for logarithmic runtime?",
            "explanation_style": "Step-by-Step",
        },
    )
    assert msg_res.status_code == 200
    assert msg_res.json()["insufficient_evidence"] is False
    assert len(msg_res.json()["source_references"]) >= 1

    assert client.get(f"/api/chat/conversations/{conv_id}", headers=h_b).status_code == 403
    assert client.post(
        f"/api/chat/conversations/{conv_id}/messages",
        headers=h_b,
        json={"question": "Steal history"},
    ).status_code == 403
    assert client.patch(
        f"/api/chat/conversations/{conv_id}", headers=h_b, json={"title": "Hijacked"}
    ).status_code == 403
    assert client.delete(f"/api/chat/conversations/{conv_id}", headers=h_b).status_code == 403

    ren = client.patch(
        f"/api/chat/conversations/{conv_id}",
        headers=h_a,
        json={"title": "Renamed Chat"},
    )
    assert ren.status_code == 200 and ren.json()["title"] == "Renamed Chat"
    assert len(client.get(f"/api/chat/conversations/{conv_id}", headers=h_a).json()["messages"]) == 2
    assert client.delete(f"/api/chat/conversations/{conv_id}", headers=h_a).status_code == 200

    # Study Planner lifecycle
    sp_gen = client.post(
        "/api/study-plans/generate",
        headers=h_a,
        json={"daily_minutes": 30, "duration_days": 7, "intensity": "Balanced"},
    )
    assert sp_gen.status_code == 201
    plan_id = sp_gen.json()["plan"]["id"]
    first_act_id = sp_gen.json()["plan"]["activities"][0]["id"]

    assert client.get(f"/api/study-plans/{plan_id}", headers=h_b).status_code == 403
    assert client.delete(f"/api/study-plans/{plan_id}", headers=h_b).status_code == 403

    sp_upd = client.patch(
        f"/api/study-plans/{plan_id}/activities/{first_act_id}",
        headers=h_a,
        json={"completion_status": "completed"},
    )
    assert sp_upd.status_code == 200
    assert sp_upd.json()["completed_activities"] == 1
    assert client.delete(f"/api/study-plans/{plan_id}", headers=h_a).status_code == 200
    assert client.get(f"/api/study-plans/{plan_id}", headers=h_a).status_code == 404


def test_api_gemini_errors_payload_limit_and_legacy_db_migration(tmp_path: Path) -> None:
    # Legacy DB without password_hash and without new practice_sessions columns migrates safely
    legacy_db = tmp_path / "legacy_api.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
        );
        INSERT INTO students (id, name, email) VALUES (1, 'Streamlit Local', 'local@example.com');
        """
    )
    conn.commit()
    conn.close()
    init_db(legacy_db)
    assert verify_schema(legacy_db)["is_valid"] is True

    # Verify Gemini errors map cleanly without leaking secrets
    for mode, expected_code in (("auth", 502), ("rate", 429), ("network", 503)):
        client, _, _ = _build_test_client(tmp_path / mode, error_mode=mode)
        reg = client.post(
            "/api/auth/register",
            json={"name": "ErrUser", "email": f"{mode}@example.com", "password": "Password123!"},
        )
        hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        up = client.post(
            "/api/documents/upload",
            headers=hdr,
            files={"file": ("err.pdf", _make_pdf_bytes(), "application/pdf")},
        )
        doc_id = up.json()["document_id"]
        proc = client.post(
            f"/api/documents/{doc_id}/process",
            headers=hdr,
            json={"extract_concepts": True, "index_embeddings": False},
        )
        assert proc.status_code == expected_code
        assert "AIzaMockApiSecretKeyDoNotLeak777" not in proc.text

    # Request size limit middleware rejects oversized Content-Length cleanly with 413
    client, _, _ = _build_test_client(tmp_path / "size")
    big = client.post(
        "/api/auth/login",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(50 * 1024 * 1024)},
    )
    assert big.status_code == 413
