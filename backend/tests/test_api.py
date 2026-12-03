"""Comprehensive automated FastAPI REST API, security, isolation, and integration tests."""

from __future__ import annotations

import base64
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
from database.db import EXPECTED_TABLES, init_db, verify_schema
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
        # React Material Analysis prompt (check before generic "concepts" match!)
        if '"detectedSubject"' in prompt:
            payload = {
                "detectedSubject": "Algorithms & Problem Solving",
                "isUncertainSubject": False,
                "suggestedCategory": "Engineering & Technology",
                "suggestedLevel": "Undergraduate",
                "pedagogyFocus": "Focus on asymptotic intuition and base-case trace checks.",
                "documentSummary": "Study notes covering Binary Search and Recursion.",
                "chapters": [
                    {"title": "Searching & Recursion", "topics": ["Binary Search", "Recursion"]}
                ],
                "concepts": [
                    {
                        "tempId": "c1",
                        "name": "Binary Search",
                        "topic": "Searching",
                        "chapterTitle": "Searching & Recursion",
                        "summary": "Halves a sorted search interval at each step for O(log n) lookup.",
                        "difficulty": "foundational",
                        "prerequisiteTempIds": [],
                        "relatedTempIds": ["c2"],
                        "sourcePages": [1],
                        "sourceEvidence": [
                            "Binary Search locates values inside a sorted array by inspecting the middle element"
                        ],
                    },
                    {
                        "tempId": "c2",
                        "name": "Recursion",
                        "topic": "Decomposition",
                        "chapterTitle": "Searching & Recursion",
                        "summary": "Breaks problems into smaller self-similar calls until a base case.",
                        "difficulty": "intermediate",
                        "prerequisiteTempIds": ["c1"],
                        "relatedTempIds": ["c1"],
                        "sourcePages": [1],
                        "sourceEvidence": [
                            "Recursion solves problems by breaking them into smaller self-similar subproblems"
                        ],
                    },
                ],
            }
            return SimpleNamespace(text=json.dumps(payload))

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

        # Assessment misconception diagnosis
        if '"misconceptionAnalysis"' in prompt:
            payload = {
                "misconceptionAnalysis": "Strengthen base-case and midpoint termination checks before advancing.",
                "recommendations": [
                    "Review Recursion termination examples in the AI Tutor.",
                    "Practice midpoint index updates on small arrays.",
                ],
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
    assert h_json["tables_count"] == len(EXPECTED_TABLES)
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

    # Verify local document processing works even when Gemini is failing,
    # and Gemini errors on AI explanation map cleanly without leaking secrets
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
        assert proc.status_code == 200
        assert proc.json()["concepts_saved"] >= 1
        concepts = client.get("/api/concepts", headers=hdr, params={"document_id": doc_id}).json()
        assert len(concepts) >= 1

        exp_err = client.post(
            f"/api/concepts/{concepts[0]['id']}/explain",
            headers=hdr,
            json={"style": "Beginner"},
        )
        assert exp_err.status_code == expected_code
        assert "AIzaMockApiSecretKeyDoNotLeak777" not in exp_err.text

    # Request size limit middleware rejects oversized Content-Length cleanly with 413
    client, _, _ = _build_test_client(tmp_path / "size")
    big = client.post(
        "/api/auth/login",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(50 * 1024 * 1024)},
    )
    assert big.status_code == 413


def test_react_frontend_compatibility_workflows_and_cookie_csrf(tmp_path: Path) -> None:
    client, _, _ = _build_test_client(tmp_path)

    # 1. Demo workspace sets HttpOnly cb_session cookie and seeds real SQLite subjects
    demo = client.post("/api/auth/demo", json={})
    assert demo.status_code == 200
    assert demo.json()["user"]["isDemo"] is True
    assert len(demo.json()["subjects"]) >= 1
    assert "cb_session" in demo.cookies

    # Cookie-only mutation without CSRF header or matching Origin must be blocked (403)
    csrf_fail = client.post("/api/subjects", json={"name": "Blocked Subject"})
    assert csrf_fail.status_code == 403

    # Adding X-Requested-With passes cookie CSRF guard
    csrf_hdr = {"X-Requested-With": "ConceptBridgeAI"}
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is True

    client.post("/api/auth/logout", headers=csrf_hdr)
    assert client.get("/api/auth/me").status_code == 401

    # 2. Register Alice & Bob (Bearer + cookie)
    reg_a = client.post(
        "/api/auth/register",
        json={"name": "Alice React", "email": "alice.react@study.edu", "password": "AlicePassword123"},
    )
    assert reg_a.status_code == 201
    h_a = {"Authorization": f"Bearer {reg_a.json()['token']}"}

    reg_b = client.post(
        "/api/auth/register",
        json={"name": "Bob React", "email": "bob.react@study.edu", "password": "BobPassword123"},
    )
    h_b = {"Authorization": f"Bearer {reg_b.json()['token']}"}

    # 3. Analyze base64 PDF + reject blank scanned PDF
    blank_doc = fitz.open()
    blank_doc.new_page()
    blank_b64 = base64.b64encode(blank_doc.tobytes()).decode("ascii")
    blank_doc.close()
    scan_res = client.post(
        "/api/materials/analyze",
        headers=h_a,
        json={"fileName": "scan.pdf", "mimeType": "application/pdf", "base64Data": blank_b64, "existingSubjectNames": []},
    )
    assert scan_res.status_code == 400
    assert scan_res.json()["extractionMeta"]["isScanned"] is True

    pdf_b64 = base64.b64encode(_make_pdf_bytes()).decode("ascii")
    an_res = client.post(
        "/api/materials/analyze",
        headers=h_a,
        json={"fileName": "algos.pdf", "mimeType": "application/pdf", "base64Data": pdf_b64, "existingSubjectNames": []},
    )
    assert an_res.status_code == 200
    an_json = an_res.json()
    assert an_json["analysis"]["detectedSubject"] == "Computer Science & Data Structures"
    assert an_json["analysis"]["extractionSource"] == "local_rule_engine"
    assert an_json["extractionMeta"]["extractionEngineStatus"] == "Local PDF Extraction Active"
    assert an_json["extractionMeta"]["duplicateWarning"] is None

    # Offline safety proof: /api/materials/analyze + /api/materials/confirm work even when Gemini fails with auth error
    offline_client, _, _ = _build_test_client(tmp_path / "offline_pdf", error_mode="auth")
    off_reg = offline_client.post(
        "/api/auth/register",
        json={"name": "Offline Material User", "email": "offline@study.edu", "password": "OfflinePassword123"},
    )
    h_off = {"Authorization": f"Bearer {off_reg.json()['token']}"}
    off_an = offline_client.post(
        "/api/materials/analyze",
        headers=h_off,
        json={"fileName": "algos.pdf", "mimeType": "application/pdf", "base64Data": pdf_b64, "existingSubjectNames": []},
    )
    assert off_an.status_code == 200
    assert len(off_an.json()["analysis"]["concepts"]) >= 2
    off_conf = offline_client.post(
        "/api/materials/confirm",
        headers=h_off,
        json={
            "targetMode": "new",
            "customSubjectName": off_an.json()["analysis"]["detectedSubject"],
            "customCategory": off_an.json()["analysis"]["suggestedCategory"],
            "customLevel": off_an.json()["analysis"]["suggestedLevel"],
            "fileName": off_an.json()["extractionMeta"]["fileName"],
            "fileHash": off_an.json()["extractionMeta"]["fileHash"],
            "mimeType": off_an.json()["extractionMeta"]["mimeType"],
            "extractedText": off_an.json()["extractionMeta"]["extractedText"],
            "rawExcerpt": off_an.json()["extractionMeta"]["excerpt"],
            "pageCount": off_an.json()["extractionMeta"]["pageCount"],
            "totalChars": off_an.json()["extractionMeta"]["totalChars"],
            "isScanned": False,
            "analysis": off_an.json()["analysis"],
        },
    )
    assert off_conf.status_code == 201

    # 4. Confirm material creates SQLite subject, chapters, concepts, chunks & embeddings
    conf = client.post(
        "/api/materials/confirm",
        headers=h_a,
        json={
            "targetMode": "new",
            "customSubjectName": an_json["analysis"]["detectedSubject"],
            "customCategory": an_json["analysis"]["suggestedCategory"],
            "customLevel": an_json["analysis"]["suggestedLevel"],
            "fileName": an_json["extractionMeta"]["fileName"],
            "fileHash": an_json["extractionMeta"]["fileHash"],
            "mimeType": an_json["extractionMeta"]["mimeType"],
            "extractedText": an_json["extractionMeta"]["extractedText"],
            "rawExcerpt": an_json["extractionMeta"]["excerpt"],
            "pageCount": an_json["extractionMeta"]["pageCount"],
            "totalChars": an_json["extractionMeta"]["totalChars"],
            "isScanned": False,
            "analysis": an_json["analysis"],
        },
    )
    assert conf.status_code == 201
    subj = conf.json()["subject"]
    sid = subj["id"]
    assert len(subj["materials"]) == 1
    assert len(subj["chapters"]) == 1
    assert len(subj["concepts"]) == 2
    c_first = subj["concepts"][0]

    # Duplicate upload detection triggers on re-analysis for Alice
    dup_an = client.post(
        "/api/materials/analyze",
        headers=h_a,
        json={"fileName": "algos.pdf", "mimeType": "application/pdf", "base64Data": pdf_b64, "existingSubjectNames": []},
    )
    assert dup_an.json()["extractionMeta"]["duplicateWarning"]["subjectId"] == sid

    # Manual concept + progress update + auto-schedule
    add_c = client.post(
        f"/api/subjects/{sid}/concepts",
        headers=h_a,
        json={
            "name": "Merge Sort",
            "topic": "Sorting",
            "summary": "Divide-and-conquer sorting in O(n log n).",
            "difficulty": "intermediate",
            "prerequisites": [c_first["id"]],
        },
    )
    assert add_c.status_code == 201
    assert len(add_c.json()["subject"]["concepts"]) == 3

    prog = client.patch(
        f"/api/subjects/{sid}/concepts/{c_first['id']}",
        headers=h_a,
        json={"mastery": 80, "status": "mastered", "incrementPractice": True},
    )
    assert prog.status_code == 200
    assert prog.json()["concept"]["mastery"] == 80

    sched = client.post(
        "/api/revision/auto-schedule",
        headers=h_a,
        json={"updates": [{"subjectId": sid, "conceptId": c_first["id"], "nextRevisionAt": "2026-12-10T09:00:00Z"}]},
    )
    assert sched.status_code == 200 and sched.json()["count"] == 1

    # 5. Document-grounded AI Tutor persists turns in SQLite
    tutor_res = client.post(
        "/api/tutor",
        headers=h_a,
        json={
            "subjectId": sid,
            "subjectName": subj["name"],
            "category": subj["category"],
            "level": subj["level"],
            "pedagogyFocus": subj["pedagogyFocus"],
            "mode": "explain",
            "conceptId": c_first["id"],
            "conceptName": c_first["name"],
            "history": [],
            "message": "How does Binary Search halve the array?",
        },
    )
    assert tutor_res.status_code == 200
    assert "Binary Search" in tutor_res.json()["reply"]
    assert "Grounded Sources:" in tutor_res.json()["reply"]

    # 6. Assessment generate hides correctIndex & explanation; submit evaluates deterministically
    a_gen = client.post(
        "/api/assessments/generate",
        headers=h_a,
        json={"subjectId": sid, "subjectName": subj["name"], "category": subj["category"], "level": subj["level"], "concepts": subj["concepts"], "count": 4},
    )
    assert a_gen.status_code == 200
    assert "correctIndex" not in a_gen.text
    assert "correct_answer" not in a_gen.text
    assert "explanation" not in a_gen.text
    gen_assess = a_gen.json()["assessment"]

    # Mix one wrong answer (index 1) so misconception feedback & weak concepts execute cleanly
    ans_map = {
        q["id"]: (1 if idx == 0 else 0)
        for idx, q in enumerate(gen_assess["questions"])
    }
    a_sub = client.post(
        "/api/assessments/submit",
        headers=h_a,
        json={"subjectId": sid, "assessmentId": gen_assess["id"], "title": gen_assess["title"], "questions": gen_assess["questions"], "answers": ans_map},
    )
    assert a_sub.status_code == 200
    sub_json = a_sub.json()
    assert isinstance(sub_json["assessment"]["scorePercent"], int)
    assert isinstance(sub_json["assessment"]["questions"][0]["correctIndex"], int)

    # Duplicate submit blocked (409)
    assert client.post(
        "/api/assessments/submit",
        headers=h_a,
        json={"subjectId": sid, "assessmentId": gen_assess["id"], "title": gen_assess["title"], "questions": gen_assess["questions"], "answers": ans_map},
    ).status_code == 409

    # 7. Cross-student IDOR protection (Bob -> 403 on Alice's subject endpoints)
    assert client.patch(f"/api/subjects/{sid}", headers=h_b, json={"name": "Hijack"}).status_code == 403
    assert client.post(f"/api/subjects/{sid}/concepts", headers=h_b, json={"name": "Inject"}).status_code == 403
    assert client.post("/api/tutor", headers=h_b, json={"subjectId": sid, "message": "Leak notes"}).status_code == 403
    assert client.post("/api/assessments/generate", headers=h_b, json={"subjectId": sid}).status_code == 403
    assert client.delete(f"/api/subjects/{sid}", headers=h_b).status_code == 403

    # Alice deletes her subject cleanly
    assert client.delete(f"/api/subjects/{sid}", headers=h_a).status_code == 200
    assert client.get("/api/subjects", headers=h_a).json()["subjects"] == []



def test_language_onboarding_pptx_ocr_revision_reschedule_and_dashboard_metrics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    from PIL import Image
    from pptx import Presentation
    import pytesseract
    import modules.multi_format_extractor as mf

    client, _, _ = _build_test_client(tmp_path)

    # 1. Newly registered user requires mandatory language selection
    reg = client.post(
        "/api/auth/register",
        json={"name": "Ananya", "email": "ananya@study.edu", "password": "Password123!"},
    )
    assert reg.status_code == 201
    user_obj = reg.json()["user"]
    assert user_obj["preferredLanguage"] is None
    assert user_obj["languageOnboarded"] is False
    hdr = {"Authorization": f"Bearer {reg.json()['token']}"}

    reg_bob = client.post(
        "/api/auth/register",
        json={"name": "Bob", "email": "bob.lang@study.edu", "password": "Password123!"},
    )
    h_bob = {"Authorization": f"Bearer {reg_bob.json()['token']}"}

    # 2. Persist Hindi then Kannada via PUT /api/auth/language and verify /api/auth/me
    lang_res = client.put("/api/auth/language", headers=hdr, json={"language": "hindi"})
    assert lang_res.status_code == 200
    assert lang_res.json()["preferredLanguage"] == "hindi"
    assert lang_res.json()["languageOnboarded"] is True

    me_res = client.get("/api/auth/me", headers=hdr)
    assert me_res.status_code == 200
    assert me_res.json()["user"]["preferredLanguage"] == "hindi"

    client.put("/api/auth/language", headers=hdr, json={"language": "kannada"})
    assert client.get("/api/auth/me", headers=hdr).json()["user"]["preferredLanguage"] == "kannada"

    # 3. Upload & analyze PPTX locally even with Gemini failing
    off_client, _, _ = _build_test_client(tmp_path / "offline_pptx", error_mode="auth")
    off_reg = off_client.post(
        "/api/auth/register",
        json={"name": "PPTX Student", "email": "pptx@study.edu", "password": "Password123!"},
    )
    h_off = {"Authorization": f"Bearer {off_reg.json()['token']}"}

    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Neural Networks"
    s1.placeholders[1].text_frame.text = "Perceptron is defined as a single-layer linear binary classifier."
    buf = io.BytesIO()
    prs.save(buf)
    pptx_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    an_pptx = off_client.post(
        "/api/materials/analyze",
        headers=h_off,
        json={
            "fileName": "nn_slides.pptx",
            "mimeType": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "base64Data": pptx_b64,
            "existingSubjectNames": [],
        },
    )
    assert an_pptx.status_code == 200
    pptx_json = an_pptx.json()
    assert pptx_json["extractionMeta"]["sourceFormat"] == "pptx"
    assert pptx_json["extractionMeta"]["unitLabel"] == "slide"
    assert len(pptx_json["analysis"]["concepts"]) >= 1

    # Confirm material -> persists concepts & materials cleanly
    conf_pptx = off_client.post(
        "/api/materials/confirm",
        headers=h_off,
        json={
            "targetMode": "new",
            "customSubjectName": pptx_json["analysis"]["detectedSubject"] or "Machine Learning",
            "customCategory": pptx_json["analysis"]["suggestedCategory"],
            "customLevel": pptx_json["analysis"]["suggestedLevel"],
            "fileName": pptx_json["extractionMeta"]["fileName"],
            "fileHash": pptx_json["extractionMeta"]["fileHash"],
            "mimeType": pptx_json["extractionMeta"]["mimeType"],
            "extractedText": pptx_json["extractionMeta"]["extractedText"],
            "rawExcerpt": pptx_json["extractionMeta"]["excerpt"],
            "pageCount": pptx_json["extractionMeta"]["pageCount"],
            "totalChars": pptx_json["extractionMeta"]["totalChars"],
            "isScanned": False,
            "analysis": pptx_json["analysis"],
        },
    )
    assert conf_pptx.status_code == 201
    saved_subj = conf_pptx.json()["subject"]
    sid = saved_subj["id"]
    mat_id = saved_subj["materials"][0]["id"]
    cid = saved_subj["concepts"][0]["id"]

    # 4. PNG OCR upload works locally (with mocked Tesseract) without calling Gemini
    fake_tess = tmp_path / "tesseract.exe"
    fake_tess.write_text("stub", encoding="utf-8")
    monkeypatch.setattr(mf, "_find_tesseract_cmd", lambda: str(fake_tess))
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda img: "Gradient Descent refers to an iterative optimization algorithm for finding local minima.",
    )
    img_buf = io.BytesIO()
    Image.new("RGB", (240, 120), color=(255, 255, 255)).save(img_buf, format="PNG")
    img_b64 = base64.b64encode(img_buf.getvalue()).decode("ascii")
    an_img = off_client.post(
        "/api/materials/analyze",
        headers=h_off,
        json={
            "fileName": "board_gd.png",
            "mimeType": "image/png",
            "base64Data": img_b64,
            "existingSubjectNames": [],
        },
    )
    assert an_img.status_code == 200
    assert an_img.json()["extractionMeta"]["sourceFormat"] == "image"

    # 5. Revision reschedule + Dashboard real metrics + IDOR isolation on material deletion
    resc = off_client.post(
        "/api/revision/reschedule",
        headers=h_off,
        json={"subjectId": sid, "conceptId": cid, "nextRevisionAt": "2026-12-20T09:00:00Z", "note": "Exam week"},
    )
    assert resc.status_code == 200
    assert resc.json()["concept"]["nextRevisionAt"] == "2026-12-20T09:00:00Z"
    assert len(resc.json()["concept"]["revisionHistory"]) >= 1

    metrics_res = off_client.get("/api/dashboard/metrics", headers=h_off)
    assert metrics_res.status_code == 200
    m_json = metrics_res.json()
    assert m_json["studyStreakDays"] >= 1
    assert m_json["learningMinutesTotal"] >= 5
    assert len(m_json["weeklyLearningChart"]) == 7
    assert len(m_json["revisionHistory"]) >= 1

    # Bob registered on the SAME off_client DB cannot delete off_client's material
    off_bob = off_client.post(
        "/api/auth/register",
        json={"name": "Off Bob", "email": "offbob@study.edu", "password": "Password123!"},
    )
    h_off_bob = {"Authorization": f"Bearer {off_bob.json()['token']}"}
    assert off_client.delete(f"/api/subjects/{sid}/materials/{mat_id}", headers=h_off_bob).status_code == 403
    assert client.delete(f"/api/subjects/{sid}/materials/{mat_id}", headers=h_bob).status_code in (403, 404)
    # Owner can delete material cleanly
    del_mat = off_client.delete(f"/api/subjects/{sid}/materials/{mat_id}", headers=h_off)
    assert del_mat.status_code == 200
    assert del_mat.json()["subject"]["materials"] == []


def test_legacy_db_upgrade_language_onboarding_forgot_password_and_demo_isolation(
    tmp_path: Path,
) -> None:
    """Reproduce and guard against pre-migration DB 500 on PUT /api/auth/language & /dashboard/metrics."""
    from database.db import SCHEMA_FILE

    legacy_db = tmp_path / "legacy_phase8.db"
    with sqlite3.connect(legacy_db) as conn:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        # Simulate Phase 8 pre-migration state where subject_id existed,
        # BEFORE preferred_language / source_format / revision_history_json were added.
        conn.execute("ALTER TABLE uploaded_documents ADD COLUMN subject_id INTEGER;")
        conn.execute("ALTER TABLE extracted_concepts ADD COLUMN subject_id INTEGER;")
        conn.execute(
            "INSERT INTO students (name, email, password_hash, is_active) VALUES ('Raghavendra R', 'raghu@example.com', 'hash', 1);"
        )
        conn.execute(
            "INSERT INTO subjects (student_id, name, category, level) VALUES (1, 'Existing Subject', 'Science', 'Undergraduate');"
        )

    settings = Settings(
        app_env="development",
        database_path=legacy_db,
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        auth_secret_key=None,  # verify persistent dev secret across reloads
        cors_allowed_origins=["http://localhost:5173"],
    )
    app_one = create_app(settings_provider=lambda: settings)
    with TestClient(app_one) as c1:
        # 1. Existing account preserved + language onboarding succeeds without OperationalError 500
        reg = c1.post(
            "/api/auth/register",
            json={
                "name": "Kiran K",
                "email": "kiran@example.com",
                "password": "StrongPassword123!",
                "rememberMe": True,
            },
        )
        assert reg.status_code == 201
        assert reg.json()["user"]["languageOnboarded"] is False
        assert reg.json()["user"]["preferredLanguage"] is None

        csrf_hdr = {"X-Requested-With": "ConceptBridgeAI"}
        for lang in ("english", "hindi", "kannada"):
            save_lang = c1.put("/api/auth/language", headers=csrf_hdr, json={"language": lang})
            assert save_lang.status_code == 200
            assert save_lang.json()["preferredLanguage"] == lang
            assert save_lang.json()["languageOnboarded"] is True

        dash = c1.get("/api/dashboard/metrics")
        assert dash.status_code == 200
        assert "studyStreakDays" in dash.json()

        # 2. Honest forgot-password endpoint
        fp = c1.post("/api/auth/forgot-password", json={"email": "kiran@example.com"})
        assert fp.status_code == 200
        assert fp.json()["recoveryConfigured"] is False

        saved_cookies = dict(c1.cookies)

    # 3. Simulated backend restart / reload keeps cookie session valid via persistent .dev_auth_secret
    app_two = create_app(settings_provider=lambda: settings)
    with TestClient(app_two, cookies=saved_cookies) as c2:
        me = c2.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["preferredLanguage"] == "kannada"
        assert me.json()["user"]["languageOnboarded"] is True

        # Logout revokes session cleanly
        assert c2.post("/api/auth/logout", headers={"X-Requested-With": "ConceptBridgeAI"}).status_code == 200
        assert c2.get("/api/auth/me").status_code == 401

        # 4. Demo session loads 2 sample subjects & stays completely isolated from Kiran/Raghu
        demo = c2.post("/api/auth/demo", json={})
        assert demo.status_code == 200
        d_json = demo.json()
        assert d_json["user"]["isDemo"] is True
        assert len(d_json["subjects"]) == 2
        assert any(len(s["assessments"]) >= 1 for s in d_json["subjects"])

        # Changing demo language works without affecting real student's saved language
        assert (
            c2.put(
                "/api/auth/language",
                headers={"X-Requested-With": "ConceptBridgeAI"},
                json={"language": "hindi"},
            ).status_code
            == 200
        )

    # Real student #1 & #2 still intact in upgraded legacy_db
    with sqlite3.connect(legacy_db) as check_conn:
        kiran_lang = check_conn.execute(
            "SELECT preferred_language FROM students WHERE email = 'kiran@example.com';"
        ).fetchone()[0]
        raghu_subj = check_conn.execute(
            "SELECT COUNT(*) FROM subjects WHERE student_id = 1;"
        ).fetchone()[0]
        assert kiran_lang == "kannada"
        assert raghu_subj == 1

