"""End-to-end tests for ConceptBridge AI engines, animations, reader, auth, and UI."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from streamlit.testing.v1 import AppTest

from src import auth
from src.concept_engine import analyze_concepts, build_concept_graph_figure
from src.pdf_processor import extract_pdf_document
from src.quiz_engine import generate_diagnostic_quiz, grade_quiz
from src.reading_assistant import (
    analyze_reading_paragraph,
    answer_student_doubt,
    generate_smart_suggestions,
    get_page_paragraphs,
    render_pdf_page_image,
    search_document_pages,
)
from src.recovery_engine import build_recovery_plan


def _make_sample_pdf_bytes() -> bytes:
    """Create a real multi-page study PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        (
            "Linear Regression is a foundational supervised learning method used to model "
            "the relationship between input features and a continuous target variable.\n\n"
            "Gradient Descent is an iterative optimization algorithm that updates model "
            "weights to minimize the loss function. For example, Linear Regression uses "
            "Gradient Descent when closed-form solutions are expensive for large datasets."
        ),
    )
    p2 = doc.new_page()
    p2.insert_text(
        (72, 72),
        (
            "Overfitting occurs when a machine learning model memorizes noise in training "
            "data instead of learning general patterns.\n\n"
            "Regularization is a technique that adds a penalty term to the loss function to "
            "prevent Overfitting and improve generalization. Cross Validation evaluates model "
            "generalization across folds."
        ),
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


class TestConceptBridgePipeline(unittest.TestCase):
    """Verify backend engines, auth, intelligent reading assistant, and full UI."""

    def test_full_learning_recovery_pipeline(self) -> None:
        pdf_bytes = _make_sample_pdf_bytes()
        extracted = extract_pdf_document(pdf_bytes, "ml_basics.pdf")

        self.assertEqual(extracted.filename, "ml_basics.pdf")
        self.assertEqual(extracted.page_count, 2)
        self.assertGreater(extracted.word_count, 40)

        concepts, graph = analyze_concepts(extracted, max_concepts=10)
        self.assertGreaterEqual(len(concepts), 3)
        self.assertGreaterEqual(graph.number_of_nodes(), 3)

        fig = build_concept_graph_figure(graph)
        self.assertGreaterEqual(len(fig.data), 2)

        questions = generate_diagnostic_quiz(concepts, num_questions=4, seed=42)
        self.assertGreaterEqual(len(questions), 2)

        answers = {questions[0].qid: questions[0].correct_answer}
        for q in questions[1:]:
            wrong = next(opt for opt in q.options if opt != q.correct_answer)
            answers[q.qid] = wrong

        result = grade_quiz(questions, answers)
        self.assertEqual(result["total"], len(questions))
        self.assertEqual(result["correct"], 1)

        plan = build_recovery_plan(
            concepts=concepts,
            graph=graph,
            mastery_map=result["concept_scores"],
            recovered_set=set(),
            threshold=70.0,
        )
        self.assertGreaterEqual(len(plan), 1)

    def test_local_authentication_and_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            db_path = Path(tmp_dir) / "test_auth.db"

            ok_weak, _, _ = auth.register_user(
                "Test User", "test@example.com", "short", "short", "English", db_path=db_path
            )
            self.assertFalse(ok_weak)

            ok_reg, _, user = auth.register_user(
                "Ananya Rao", "ananya@example.com", "Bridge2026", "Bridge2026", "Kannada", db_path=db_path
            )
            self.assertTrue(ok_reg)
            self.assertEqual(user["preferred_language"], "Kannada")

            ok_dup, _, _ = auth.register_user(
                "Ananya Rao", "ananya@example.com", "Bridge2026", "Bridge2026", "English", db_path=db_path
            )
            self.assertFalse(ok_dup)

            ok_bad, _, _ = auth.authenticate_user("ananya@example.com", "Wrong999", db_path=db_path)
            self.assertFalse(ok_bad)
            ok_login, _, auth_user = auth.authenticate_user("ananya@example.com", "Bridge2026", db_path=db_path)
            self.assertTrue(ok_login)

            tok = auth.create_remember_token(auth_user["id"], db_path=db_path)
            self.assertIsNotNone(auth.verify_remember_token(tok, db_path=db_path))
            auth.revoke_remember_token(tok, db_path=db_path)
            self.assertIsNone(auth.verify_remember_token(tok, db_path=db_path))

            ok_req, _, reset_code = auth.request_password_reset("ananya@example.com", db_path=db_path)
            self.assertTrue(ok_req)
            ok_reset, _ = auth.complete_password_reset(
                "ananya@example.com", reset_code, "NewBridge2026", "NewBridge2026", db_path=db_path
            )
            self.assertTrue(ok_reset)
            ok_new, _, _ = auth.authenticate_user("ananya@example.com", "NewBridge2026", db_path=db_path)
            self.assertTrue(ok_new)

    def test_reading_assistant_multilingual_and_smart_suggestions(self) -> None:
        pdf_bytes = _make_sample_pdf_bytes()
        extracted = extract_pdf_document(pdf_bytes, "ml_basics.pdf")
        concepts, graph = analyze_concepts(extracted, max_concepts=10)

        # Page rendering with zoom + search + paragraphs
        png_bytes = render_pdf_page_image(pdf_bytes, 1, zoom=1.4)
        self.assertIsNotNone(png_bytes)
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))

        hits = search_document_pages(extracted, "Overfitting")
        self.assertTrue(any(h["page"] == 2 for h in hits))

        paras = get_page_paragraphs(extracted.pages[0].text)
        self.assertGreaterEqual(len(paras), 1)

        # Multilingual assistant checks
        for lang in ("English", "Kannada", "Hindi"):
            res = analyze_reading_paragraph(
                doc=extracted,
                page_number=1,
                paragraph_text=paras[0],
                concepts=concepts,
                graph=graph,
                language=lang,
            )
            self.assertTrue(res["simplified_bullets"])
            self.assertTrue(res["important_points"])
            self.assertTrue(res["labels"]["simplify"])

        # Doubt answering strictly from PDF
        ans_found = answer_student_doubt(extracted, "How does Regularization prevent Overfitting?", concepts)
        self.assertTrue(ans_found["found"])
        self.assertTrue(any(m["page"] == 2 for m in ans_found["matches"]))

        ans_missing = answer_student_doubt(extracted, "What is photosynthesis chlorophyll?", concepts)
        self.assertFalse(ans_missing["found"])

        # Smart suggestions + dismiss filtering
        sugs = generate_smart_suggestions(
            page_number=1,
            paragraph_text=paras[0],
            concepts=concepts,
            graph=graph,
            mastery_map={},
            dismissed_ids=set(),
        )
        self.assertGreaterEqual(len(sugs), 1)
        sugs_after_dismiss = generate_smart_suggestions(
            page_number=1,
            paragraph_text=paras[0],
            concepts=concepts,
            graph=graph,
            mastery_map={},
            dismissed_ids={sugs[0]["id"]},
        )
        self.assertNotIn(sugs[0]["id"], [s["id"] for s in sugs_after_dismiss])

    def test_streamlit_opening_auth_reader_and_logout_flow(self) -> None:
        app_path = Path(__file__).resolve().parent.parent / "app.py"

        with tempfile.TemporaryDirectory() as tmp_dir:
            temp_db = Path(tmp_dir) / "ui_test.db"
            with patch.object(auth, "DEFAULT_DB_PATH", temp_db):
                at = AppTest.from_file(str(app_path), default_timeout=15)
                at.run()
                self.assertFalse(at.exception, f"Opening animation raised exception: {at.exception}")

                # Step 2: Opening animation appears first, Skip moves to Login
                skip_btns = [b for b in at.button if "Skip Intro" in b.label]
                self.assertTrue(skip_btns, "Opening animation should have Skip Intro button")
                skip_btns[0].click().run()
                self.assertFalse(at.exception)
                self.assertTrue(at.session_state["opening_seen"])

                # Registration flow check
                create_btns = [b for b in at.button if "Create New Account" in b.label]
                self.assertTrue(create_btns)
                create_btns[0].click().run()
                self.assertFalse(at.exception)
                self.assertEqual(list(at.selectbox[0].options), ["English", "Kannada", "Hindi"])

                back_btns = [b for b in at.button if "Back to Login" in b.label]
                back_btns[0].click().run()
                self.assertFalse(at.exception)

                # Invalid login must NOT trigger welcome animation or dashboard
                at.text_input[0].set_value("nobody@example.com")
                at.text_input[1].set_value("WrongPass1")
                login_btn = [b for b in at.button if "Enter Your Learning Space" in b.label][0]
                login_btn.click().run()
                self.assertFalse(at.exception)
                self.assertIsNone(at.session_state["auth_user"])
                self.assertIsNone(at.session_state["auth_transition"])

                # Register real user & perform valid login through UI
                ok_reg, _, _ = auth.register_user(
                    "Kavya Nair", "kavya@example.com", "Learn2026", "Learn2026", "Kannada", db_path=temp_db
                )
                self.assertTrue(ok_reg)

                at.text_input[0].set_value("kavya@example.com")
                at.text_input[1].set_value("Learn2026")
                login_btn = [b for b in at.button if "Enter Your Learning Space" in b.label][0]
                login_btn.click().run()
                self.assertFalse(at.exception)

                # Step 3: Login success animation appears and continues to Dashboard
                self.assertEqual(at.session_state["auth_transition"], "login_success")
                cont_btns = [b for b in at.button if "Continue to Dashboard" in b.label]
                self.assertTrue(cont_btns, "Login success animation should display Continue button")
                cont_btns[0].click().run()
                self.assertFalse(at.exception)
                self.assertIsNone(at.session_state["auth_transition"])

                # Verify all 10 sidebar items exist
                nav_radio = at.sidebar.radio[0]
                self.assertEqual(
                    list(nav_radio.options),
                    [
                        "Dashboard",
                        "Upload Study Material",
                        "Study Reader",
                        "Concept Analysis",
                        "Diagnostic Quiz",
                        "Learning Recovery Plan",
                        "Learning Progress",
                        "Settings",
                        "User Profile",
                        "Logout",
                    ],
                )

                # Load real PDF + concepts + quiz results and verify every workspace page
                pdf_bytes = _make_sample_pdf_bytes()
                extracted = extract_pdf_document(pdf_bytes, "demo_notes.pdf")
                concepts, graph = analyze_concepts(extracted, max_concepts=8)
                questions = generate_diagnostic_quiz(concepts, num_questions=3)
                answers = {q.qid: q.options[0] for q in questions}
                result = grade_quiz(questions, answers)

                at.session_state["pdf_bytes"] = pdf_bytes
                at.session_state["document"] = extracted
                at.session_state["concepts"] = concepts
                at.session_state["concept_graph"] = graph
                at.session_state["mastery_map"] = result["concept_scores"]
                at.session_state["quiz_history"] = [
                    {
                        "attempt": 1,
                        "timestamp": "18:20:00",
                        "accuracy": result["accuracy"],
                        "correct": result["correct"],
                        "total": result["total"],
                    }
                ]

                for page in [
                    "Dashboard",
                    "Upload Study Material",
                    "Study Reader",
                    "Concept Analysis",
                    "Diagnostic Quiz",
                    "Learning Recovery Plan",
                    "Learning Progress",
                    "Settings",
                    "User Profile",
                ]:
                    at.sidebar.radio[0].set_value(page).run()
                    self.assertFalse(at.exception, f"Page '{page}' raised exception: {at.exception}")

                # 2-concept edge case in Diagnostic Quiz
                at.session_state["concepts"] = concepts[:2]
                at.session_state["quiz_questions"] = []
                at.sidebar.radio[0].set_value("Diagnostic Quiz").run()
                self.assertFalse(at.exception)

                # Step 4: Logout confirmation -> secure clear -> 3D Thank-You -> Login
                at.sidebar.radio[0].set_value("Logout").run()
                self.assertFalse(at.exception)
                signout_btns = [b for b in at.button if "Yes, Sign Out" in b.label]
                self.assertTrue(signout_btns, "Logout confirmation button should appear")
                signout_btns[0].click().run()
                self.assertFalse(at.exception)

                self.assertIsNone(at.session_state["auth_user"])
                self.assertIsNone(at.session_state["document"])
                self.assertEqual(at.session_state["auth_transition"], "logout_bye")

                ret_btns = [b for b in at.button if "Return to Login" in b.label]
                self.assertTrue(ret_btns, "Logout thank-you animation should have Return to Login")
                ret_btns[0].click().run()
                self.assertFalse(at.exception)
                self.assertTrue(any("Enter Your Learning Space" in b.label for b in at.button))


if __name__ == "__main__":
    unittest.main()
