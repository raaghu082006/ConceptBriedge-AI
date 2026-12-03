"""Targeted tests for multi-PDF management, Practice Zone scoping, FK-safe deletion, replace & reprocess."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient

from api.dependencies import get_ai_engine
from api.main import create_app
from config.settings import Settings
from modules.ai_engine import GeminiAIEngine


def _build_pdf_bytes(title_text: str, body_text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        fitz.Rect(45, 45, 550, 790),
        f"{title_text}\n\n{body_text}",
        fontsize=11,
    )
    raw = doc.tobytes()
    doc.close()
    return raw


def _build_blank_pdf_bytes() -> bytes:
    doc = fitz.open()
    doc.new_page()
    raw = doc.tobytes()
    doc.close()
    return raw


class _CapturingQuizModels:
    """Fake Gemini client capturing assessment prompts while tracking concept_ids cleanly."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def embed_content(self, *, model: str, contents, config=None):
        texts = [contents] if isinstance(contents, str) else list(contents)
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.5, 0.25, 0.1, 0.05]) for _ in texts]
        )

    def generate_content(self, *, model: str, contents, config=None):
        prompt = str(contents)
        self.prompts.append(prompt)
        if '"questions"' in prompt:
            # Parse supplied concept IDs/names directly from the prompt's CONCEPTS JSON block
            concept_id = 1
            concept_name = "Topic"
            marker = "CONCEPTS:\n"
            if marker in prompt:
                after = prompt.split(marker, 1)[1].split("\n\nMATERIAL CONTEXT:", 1)[0]
                try:
                    parsed = json.loads(after)
                    if parsed:
                        concept_id = int(parsed[0]["concept_id"])
                        concept_name = str(parsed[0]["concept_name"])
                except Exception:
                    pass
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "questions": [
                            {
                                "question_text": f"Which statement accurately describes {concept_name}?",
                                "question_type": "mcq",
                                "options": [
                                    f"{concept_name} primary mechanism",
                                    "Unrelated distractor one",
                                    "Unrelated distractor two",
                                    "Unrelated distractor three",
                                ],
                                "correct_answer": f"{concept_name} primary mechanism",
                                "explanation": f"{concept_name} operates cleanly according to the study document.",
                                "difficulty": "Intermediate",
                                "concept_id": concept_id,
                                "concept_name": concept_name,
                                "source_evidence": [f"{concept_name} evidence"],
                                "source_pages": [1],
                                "confidence": 0.9,
                            }
                        ]
                    }
                )
            )
        if '"misconceptionAnalysis"' in prompt:
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "misconceptionAnalysis": "Review document definitions carefully.",
                        "recommendations": ["Re-read highlighted document pages."],
                    }
                )
            )
        return SimpleNamespace(text="{}")


def _make_client(tmp_path: Path) -> tuple[TestClient, Settings, _CapturingQuizModels]:
    settings = Settings(
        app_env="testing",
        database_path=tmp_path / "pdf_mgmt.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key="AIzaTestKeyUnusedForPDFs",
        llm_model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        auth_secret_key="test-secret-signing-key-more-than-32-chars",
        auth_token_ttl_minutes=60,
        cors_allowed_origins=["http://localhost:5173"],
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
    )
    models = _CapturingQuizModels()
    engine = GeminiAIEngine(settings=settings, client=SimpleNamespace(models=models))
    app = create_app(settings_provider=lambda: settings)
    app.dependency_overrides[get_ai_engine] = lambda: engine
    return TestClient(app), settings, models


def _register_and_headers(client: TestClient, name: str, email: str) -> dict[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.put("/api/auth/language", headers=headers, json={"language": "english"}).status_code == 200
    return headers


def _upload_and_confirm_pdf(
    client: TestClient,
    headers: dict[str, str],
    *,
    file_name: str,
    title: str,
    body: str,
    target_mode: str = "existing",
    existing_subject_id: str | None = None,
    custom_subject_name: str = "Operating Systems",
) -> dict:
    pdf_bytes = _build_pdf_bytes(title, body)
    b64 = base64.b64encode(pdf_bytes).decode("ascii")
    analyze_res = client.post(
        "/api/materials/analyze",
        headers=headers,
        json={
            "fileName": file_name,
            "mimeType": "application/pdf",
            "base64Data": b64,
            "existingSubjectNames": [custom_subject_name] if target_mode == "existing" else [],
        },
    )
    assert analyze_res.status_code == 200, analyze_res.text
    meta = analyze_res.json()["extractionMeta"]
    analysis = analyze_res.json()["analysis"]

    confirm_res = client.post(
        "/api/materials/confirm",
        headers=headers,
        json={
            "targetMode": target_mode,
            "existingSubjectId": existing_subject_id,
            "customSubjectName": custom_subject_name,
            "customCategory": "Computer Science",
            "customLevel": "Undergraduate",
            "fileName": meta["fileName"],
            "fileHash": meta["fileHash"],
            "mimeType": meta["mimeType"],
            "extractedText": meta["extractedText"],
            "rawExcerpt": meta["excerpt"],
            "pageCount": meta["pageCount"],
            "totalChars": meta["totalChars"],
            "isScanned": False,
            "base64Data": b64,
            "analysis": analysis,
        },
    )
    assert confirm_res.status_code == 201, confirm_res.text
    return confirm_res.json()["subject"]


def test_multi_pdf_scoping_practice_zone_and_fk_safe_delete(tmp_path: Path) -> None:
    client, _settings, models = _make_client(tmp_path)
    headers = _register_and_headers(client, "Priya", "priya@study.edu")

    # Create Subject 1 and upload PDF A then PDF B into the SAME subject
    sub1_create = client.post(
        "/api/subjects",
        headers=headers,
        json={"name": "Operating Systems", "category": "Computer Science", "level": "Undergraduate"},
    )
    assert sub1_create.status_code == 201
    sid1 = sub1_create.json()["subject"]["id"]

    sub_after_a = _upload_and_confirm_pdf(
        client,
        headers,
        file_name="os_memory.pdf",
        title="Virtual Memory and Paging",
        body=(
            "Virtual Memory is defined as a memory management technique that maps virtual addresses to physical frames. "
            "Page Replacement Algorithms decide which page frame to evict on a page fault.\n\n"
            "Shared Synchronization ensures critical sections avoid race conditions."
        ),
        existing_subject_id=sid1,
    )
    assert len(sub_after_a["materials"]) == 1
    doc_a_id = sub_after_a["materials"][0]["id"]
    doc_a_concepts = [c for c in sub_after_a["concepts"] if c["documentId"] == doc_a_id]
    assert len(doc_a_concepts) >= 1

    # Upload PDF B including a DIFFERENT topic + repeating one overlapping term cleanly per-document
    sub_after_b = _upload_and_confirm_pdf(
        client,
        headers,
        file_name="os_filesystems.pdf",
        title="Inode File Systems and Journaling",
        body=(
            "Inode Structure refers to a filesystem metadata table storing block pointers and file permissions. "
            "Journaling File System writes intent logs before modifying disk metadata blocks.\n\n"
            "Shared Synchronization coordinates disk cache flushes safely."
        ),
        existing_subject_id=sid1,
    )
    assert len(sub_after_b["materials"]) == 2
    doc_b_id = next(m["id"] for m in sub_after_b["materials"] if m["fileName"] == "os_filesystems.pdf")
    doc_b_concepts = [c for c in sub_after_b["concepts"] if c["documentId"] == doc_b_id]
    assert len(doc_b_concepts) >= 2
    # Confirm PDF A's concepts didn't vanish or block PDF B's own document-scoped concepts
    assert any(c["documentId"] == doc_a_id for c in sub_after_b["concepts"])

    # Practice Zone scoped strictly to PDF B should ONLY pass PDF B concepts & chunks (zero PDF A bias!)
    models.prompts.clear()
    gen_b = client.post(
        "/api/assessments/generate",
        headers=headers,
        json={
            "subjectId": sid1,
            "subjectName": "Operating Systems",
            "documentId": doc_b_id,
            "count": 1,
        },
    )
    assert gen_b.status_code == 200, gen_b.text
    prompt_b = models.prompts[-1]
    assert "Inode" in prompt_b or "Journaling" in prompt_b
    assert "Virtual Memory" not in prompt_b

    # Subject-wide Practice Zone should interleave chunks from BOTH PDF A and PDF B
    models.prompts.clear()
    gen_all = client.post(
        "/api/assessments/generate",
        headers=headers,
        json={"subjectId": sid1, "subjectName": "Operating Systems", "count": 1},
    )
    assert gen_all.status_code == 200, gen_all.text
    prompt_all = models.prompts[-1]
    assert "Virtual Memory" in prompt_all
    assert ("Inode" in prompt_all or "Journaling" in prompt_all)

    # Generate & submit a quiz tied directly to PDF A (`documentId = doc_a_id`) to test FK cleanup on delete!
    gen_a = client.post(
        "/api/assessments/generate",
        headers=headers,
        json={"subjectId": sid1, "subjectName": "Operating Systems", "documentId": doc_a_id, "count": 1},
    )
    assert gen_a.status_code == 200
    quiz_a = gen_a.json()["assessment"]
    sub_a = client.post(
        "/api/assessments/submit",
        headers=headers,
        json={
            "subjectId": sid1,
            "assessmentId": quiz_a["id"],
            "title": quiz_a["title"],
            "documentId": doc_a_id,
            "questions": quiz_a["questions"],
            "answers": {quiz_a["questions"][0]["id"]: 0},
            "timeTakenSeconds": 12,
        },
    )
    assert sub_a.status_code == 200, sub_a.text

    # Deleting PDF A now MUST succeed cleanly without FK IntegrityError 500 and leave PDF B + quiz review intact!
    del_a = client.delete(f"/api/subjects/{sid1}/materials/{doc_a_id}", headers=headers)
    assert del_a.status_code == 200, del_a.text
    remaining_subj = del_a.json()["subject"]
    assert [m["id"] for m in remaining_subj["materials"]] == [doc_b_id]
    assert any(c["documentId"] == doc_b_id for c in remaining_subj["concepts"])

    review_a = client.get(f"/api/assessments/{quiz_a['id']}/review", headers=headers)
    assert review_a.status_code == 200


def test_two_subjects_replace_reprocess_inspect_and_student_isolation(tmp_path: Path) -> None:
    client, _settings, _models = _make_client(tmp_path)
    h1 = _register_and_headers(client, "Student One", "one@study.edu")
    h2 = _register_and_headers(client, "Student Two", "two@study.edu")

    # Separate Subject 1 & Subject 2 cleanly
    s1 = client.post(
        "/api/subjects",
        headers=h1,
        json={"name": "Networks", "category": "Computer Science", "level": "Undergraduate"},
    ).json()["subject"]
    s2 = client.post(
        "/api/subjects",
        headers=h1,
        json={"name": "Databases", "category": "Computer Science", "level": "Undergraduate"},
    ).json()["subject"]

    s1_after = _upload_and_confirm_pdf(
        client,
        h1,
        file_name="tcp_notes.pdf",
        title="TCP Congestion Control",
        body="Slow Start doubles the congestion window each round trip time during connection startup.",
        existing_subject_id=s1["id"],
        custom_subject_name="Networks",
    )
    s2_after = _upload_and_confirm_pdf(
        client,
        h1,
        file_name="sql_notes.pdf",
        title="B-Tree Indexing and ACID Transactions",
        body="Write-Ahead Logging guarantees transaction durability and atomicity during system crash recovery.",
        existing_subject_id=s2["id"],
        custom_subject_name="Databases",
    )

    doc1_id = s1_after["materials"][0]["id"]
    doc2_id = s2_after["materials"][0]["id"]

    # Detail inspection returns strictly document 1 text/concepts
    det1 = client.get(f"/api/subjects/{s1['id']}/materials/{doc1_id}", headers=h1)
    assert det1.status_code == 200
    assert "Slow Start" in det1.json()["material"]["extractedText"]
    assert "Write-Ahead Logging" not in det1.json()["material"]["extractedText"]
    assert all(c["documentId"] == doc1_id for c in det1.json()["material"]["concepts"])

    # Invalid replacement (blank PDF requiring OCR) must fail cleanly AND preserve original PDF 1 untouched
    blank_b64 = base64.b64encode(_build_blank_pdf_bytes()).decode("ascii")
    bad_rep = client.post(
        f"/api/subjects/{s1['id']}/materials/{doc1_id}/replace",
        headers=h1,
        json={"fileName": "blank_scan.pdf", "mimeType": "application/pdf", "base64Data": blank_b64},
    )
    assert bad_rep.status_code == 400
    still_det1 = client.get(f"/api/subjects/{s1['id']}/materials/{doc1_id}", headers=h1).json()["material"]
    assert still_det1["fileName"] == "tcp_notes.pdf"
    assert "Slow Start" in still_det1["extractedText"]

    # Valid replacement replaces filename & concepts completely without mixing old Slow Start concepts
    new_pdf_b64 = base64.b64encode(
        _build_pdf_bytes(
            "Quic Protocol Overview",
            "Multiplexed Streams eliminate head-of-line blocking over UDP transport connections.",
        )
    ).decode("ascii")
    ok_rep = client.post(
        f"/api/subjects/{s1['id']}/materials/{doc1_id}/replace",
        headers=h1,
        json={"fileName": "quic_transport.pdf", "mimeType": "application/pdf", "base64Data": new_pdf_b64},
    )
    assert ok_rep.status_code == 200, ok_rep.text
    rep_det = client.get(f"/api/subjects/{s1['id']}/materials/{doc1_id}", headers=h1).json()["material"]
    assert rep_det["fileName"] == "quic_transport.pdf"
    assert "Multiplexed Streams" in rep_det["extractedText"]
    assert "Slow Start" not in rep_det["extractedText"]

    # Reprocess uses stored PDF bytes cleanly without LLM calls
    rep_res = client.post(f"/api/subjects/{s1['id']}/materials/{doc1_id}/reprocess", headers=h1)
    assert rep_res.status_code == 200, rep_res.text
    assert any(m["extractionStatus"] == "completed" for m in rep_res.json()["subject"]["materials"])

    # Simulate lost file & empty text -> explicit 422 failure status persisted & empty-doc assessment blocked cleanly
    import sqlite3

    with sqlite3.connect(str(_settings.database_path)) as conn:
        conn.execute(
            "UPDATE uploaded_documents SET file_path = NULL, extracted_text = '', raw_text = '' WHERE id = ?;",
            (int(doc1_id),),
        )
        conn.execute("DELETE FROM extracted_concepts WHERE document_id = ?;", (int(doc1_id),))
        conn.commit()
    fail_rep = client.post(f"/api/subjects/{s1['id']}/materials/{doc1_id}/reprocess", headers=h1)
    assert fail_rep.status_code == 422
    failed_det = client.get(f"/api/subjects/{s1['id']}/materials/{doc1_id}", headers=h1).json()["material"]
    assert failed_det["extractionStatus"] == "failed"
    assert failed_det["extractionError"]

    empty_gen = client.post(
        "/api/assessments/generate",
        headers=h1,
        json={"subjectId": s1["id"], "subjectName": "Networks", "documentId": doc1_id, "count": 1},
    )
    assert empty_gen.status_code == 400
    assert "no extracted concepts" in empty_gen.json()["detail"].lower()

    # Cross-student isolation blocks inspect, replace, reprocess, delete, and document assessment
    assert client.get(f"/api/subjects/{s1['id']}/materials/{doc1_id}", headers=h2).status_code == 403
    assert client.post(f"/api/subjects/{s1['id']}/materials/{doc1_id}/reprocess", headers=h2).status_code == 403
    assert client.delete(f"/api/subjects/{s2['id']}/materials/{doc2_id}", headers=h2).status_code == 403
    assert client.post(
        "/api/assessments/generate",
        headers=h2,
        json={"subjectId": s1["id"], "subjectName": "Networks", "documentId": doc1_id},
    ).status_code == 403
