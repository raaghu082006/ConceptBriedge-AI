"""Tests for completed assessment history & individual assessment review retrieval."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from api.main import create_app
from config.settings import Settings


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="testing",
        database_path=tmp_path / "assessment_review_test.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        tts_cache_dir=tmp_path / "tts_cache",
        cors_allowed_origins=["http://localhost:5173"],
    )


def test_assessment_history_and_review_retrieval_and_isolation(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    app = create_app(settings_provider=lambda: settings)

    with TestClient(app) as client:
        reg_a = client.post(
            "/api/auth/register",
            json={"name": "Student A", "email": "student.a@test.edu", "password": "StrongPassword123!"},
        ).json()
        hdr_a = {"Authorization": f"Bearer {reg_a['token']}"}

        reg_b = client.post(
            "/api/auth/register",
            json={"name": "Student B", "email": "student.b@test.edu", "password": "StrongPassword123!"},
        ).json()
        hdr_b = {"Authorization": f"Bearer {reg_b['token']}"}

        subj_res = client.post(
            "/api/subjects",
            headers=hdr_a,
            json={"name": "Computer Networks", "category": "Engineering"},
        )
        assert subj_res.status_code == 201
        subj_id = subj_res.json()["subject"]["id"]

        c_res = client.post(
            f"/api/subjects/{subj_id}/concepts",
            headers=hdr_a,
            json={
                "name": "TCP Handshake",
                "topic": "Transport Layer",
                "summary": "Three-way SYN, SYN-ACK, ACK sequence.",
                "difficulty": "intermediate",
            },
        )
        assert c_res.status_code == 201
        cid = c_res.json()["concept"]["id"]

        # Submit diagnostic assessment with 1 correct, 1 incorrect, and 1 unanswered question + timing
        submit_res = client.post(
            "/api/assessments/submit",
            headers=hdr_a,
            json={
                "subjectId": subj_id,
                "assessmentId": "local-diag-1",
                "title": "Transport Layer Mastery Quiz",
                "timeTakenSeconds": 95,
                "questions": [
                    {
                        "id": "q-1",
                        "conceptId": cid,
                        "prompt": "Which flags complete the TCP three-way handshake?",
                        "options": ["SYN, SYN-ACK, ACK", "FIN, ACK", "RST, SYN", "PSH, URG"],
                        "correctIndex": 0,
                        "explanation": "Client sends SYN, server replies SYN-ACK, client confirms ACK.",
                    },
                    {
                        "id": "q-2",
                        "conceptId": cid,
                        "prompt": "Which protocol provides reliable ordered byte streams?",
                        "options": ["UDP", "TCP", "ICMP", "ARP"],
                        "correctIndex": 1,
                        "explanation": "TCP guarantees ordered reliable delivery with sequence numbers.",
                    },
                    {
                        "id": "q-3",
                        "conceptId": cid,
                        "prompt": "What port does HTTPS commonly use?",
                        "options": ["80", "22", "443", "53"],
                        "correctIndex": 2,
                        "explanation": "HTTPS defaults to TCP port 443.",
                    },
                ],
                "answers": {
                    "q-1": 0,  # correct
                    "q-2": 0,  # incorrect
                },
            },
        )
        assert submit_res.status_code == 200
        created_id = submit_res.json()["assessment"]["id"]

        # List completed assessments for Student A
        hist_a = client.get("/api/assessments", headers=hdr_a)
        assert hist_a.status_code == 200
        assert len(hist_a.json()["assessments"]) == 1

        # Student B sees zero of Student A's assessments
        hist_b = client.get("/api/assessments", headers=hdr_b)
        assert hist_b.status_code == 200
        assert hist_b.json()["assessments"] == []

        # Student A retrieves complete dedicated review (safe across page refresh)
        rev_a = client.get(f"/api/assessments/{created_id}/review", headers=hdr_a)
        assert rev_a.status_code == 200
        ass = rev_a.json()["assessment"]
        assert ass["title"] == "Transport Layer Mastery Quiz"
        assert ass["subjectName"] == "Computer Networks"
        assert ass["totalQuestions"] == 3
        assert ass["correctCount"] == 1
        assert ass["incorrectCount"] == 1
        assert ass["unansweredCount"] == 1
        assert ass["timeTakenSeconds"] == 95
        assert ass["performanceStatus"] == "Foundational Review Needed"
        assert len(ass["topicBreakdown"]) == 1
        assert ass["questions"][0]["status"] == "correct"
        assert ass["questions"][1]["status"] == "incorrect"
        assert ass["questions"][2]["status"] == "unanswered"
        assert ass["questions"][2]["selectedIndex"] is None
        assert ass["questions"][2]["correctIndex"] == 2

        # Cross-student review retrieval strictly blocked with 403 Forbidden
        rev_b = client.get(f"/api/assessments/{created_id}/review", headers=hdr_b)
        assert rev_b.status_code == 403
