"""Workspace views for ConceptBridge AI's premium Steel Gray educational platform."""

from __future__ import annotations

from datetime import datetime
import html
import re
from typing import Callable, Dict, List

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.auth import (
    SUPPORTED_LANGUAGES,
    change_user_password,
    get_user_activity,
    log_user_activity,
    record_document_analyzed,
    update_user_profile,
)
from src.concept_engine import analyze_concepts, build_concept_graph_figure
from src.pdf_processor import (
    MAX_FILE_SIZE_MB,
    detect_headings,
    extract_pdf_document,
    validate_file_size,
)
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
from src.styles import PALETTE, brand_logo_svg, render_metric_card


def _apply_plotly_theme(fig: go.Figure, height: int = 310) -> go.Figure:
    fig.update_layout(
        paper_bgcolor=PALETTE["deep_charcoal"],
        plot_bgcolor=PALETTE["midnight_charcoal"],
        font=dict(color=PALETTE["frost_silver"], family="Plus Jakarta Sans, sans-serif"),
        margin=dict(l=18, r=18, t=36, b=18),
        height=height,
        xaxis=dict(gridcolor="rgba(255, 255, 255, 0.08)"),
        yaxis=dict(gridcolor="rgba(255, 255, 255, 0.08)"),
    )
    return fig


def _format_file_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _analyze_pdf_bytes(file_bytes: bytes, filename: str) -> bool:
    """Run PyMuPDF extraction and NetworkX concept analysis, then persist stats."""
    max_concepts = int(st.session_state.get("max_concepts", 12))
    progress_bar = st.progress(10, text="Reading uploaded PDF...")

    try:
        progress_bar.progress(35, text="Extracting pages and text structure...")
        doc = extract_pdf_document(file_bytes, filename)
        progress_bar.progress(72, text="Identifying concepts and prerequisite connections...")
        concepts, graph = analyze_concepts(doc, max_concepts=max_concepts)
        progress_bar.progress(100, text="Document ready for study!")
    except ValueError as err:
        progress_bar.empty()
        st.error(str(err))
        return False

    file_sig = f"{filename}:{len(file_bytes)}"
    st.session_state["pdf_bytes"] = file_bytes
    st.session_state["document"] = doc
    st.session_state["concepts"] = concepts
    st.session_state["concept_graph"] = graph
    st.session_state["processed_file_sig"] = file_sig
    st.session_state["reader_page"] = 1
    st.session_state["visited_pages"] = {1}
    st.session_state["dismissed_suggestions"] = set()
    st.session_state["quiz_questions"] = []
    st.session_state["quiz_num_q"] = None
    st.session_state["latest_quiz_result"] = None
    st.session_state["quiz_history"] = []
    st.session_state["mastery_map"] = {}
    st.session_state["recovered_concepts"] = set()
    st.session_state["quiz_seed"] = 42

    user = st.session_state.get("auth_user")
    if user is not None:
        new_count = record_document_analyzed(
            user_id=user["id"],
            filename=doc.filename,
            page_count=doc.page_count,
            concept_count=len(concepts),
        )
        updated_user = dict(user)
        updated_user["docs_analyzed"] = new_count
        st.session_state["auth_user"] = updated_user

    return True


def _compute_recommended_steps(
    doc,
    concepts: list,
    mastery_map: Dict[str, float],
    recovered_set: set[str],
    threshold: float,
) -> List[dict]:
    """Derive next learning steps strictly from actual session state."""
    if doc is None:
        return [
            {
                "title": "Upload your study material",
                "desc": "Upload a lecture PDF or textbook chapter to begin mapping concepts.",
                "page": "Upload Study Material",
                "btn": "Upload PDF →",
            },
            {
                "title": "Confirm your language & mastery preferences",
                "desc": "Choose English, Kannada, or Hindi in Settings.",
                "page": "Settings",
                "btn": "Open Settings",
            },
        ]

    if not mastery_map:
        return [
            {
                "title": "Open the Intelligent Study Reader",
                "desc": f"Read {doc.filename} with simplified explanations, examples, and doubt solving.",
                "page": "Study Reader",
                "btn": "Open Study Reader →",
            },
            {
                "title": "Take the Diagnostic Quiz",
                "desc": f"Test your understanding across the {len(concepts)} extracted concepts.",
                "page": "Diagnostic Quiz",
                "btn": "Start Quiz →",
            },
        ]

    gaps = [
        name
        for name, score in mastery_map.items()
        if score < threshold and name not in recovered_set
    ]
    if gaps:
        return [
            {
                "title": f"Recover {len(gaps)} knowledge gap(s)",
                "desc": f"Priority concepts: {', '.join(gaps[:3])}. Follow prerequisite order.",
                "page": "Learning Recovery Plan",
                "btn": "Open Recovery Plan →",
            },
            {
                "title": "Review weak sections in Study Reader",
                "desc": "Use real-world examples and Ask Your Doubt on tricky paragraphs.",
                "page": "Study Reader",
                "btn": "Open Study Reader",
            },
        ]

    return [
        {
            "title": "Great mastery across tested concepts",
            "desc": "Upload a new document or inspect your full Concept Map.",
            "page": "Concept Analysis",
            "btn": "View Concept Map →",
        },
        {
            "title": "Inspect your Learning Progress",
            "desc": "Review quiz history, improved concepts, and milestones.",
            "page": "Learning Progress",
            "btn": "Open Progress",
        },
    ]


def _friendly_progress_message(
    doc,
    mastery_map: Dict[str, float],
    recovered_set: set[str],
    threshold: float,
) -> str:
    if doc is None:
        return "Begin your journey by uploading your first study material—every concept starts with one clear step."
    if not mastery_map:
        return "Your study material is mapped! Read a section in Study Reader or try a Diagnostic Quiz to discover your strengths."
    gaps = [c for c, v in mastery_map.items() if v < threshold and c not in recovered_set]
    if not gaps:
        return "Wonderful work! You have mastered or recovered every tested concept in this material."
    if recovered_set:
        return "You're making progress! Keep building your understanding one concept at a time."
    return "You've identified clear focus areas—tackle them one prerequisite at a time in your Recovery Plan."


def render_landing_page(navigate_to: Callable[[str], None]) -> None:
    """Public landing page shown before authentication.

    Explains the ConceptBridge AI value proposition, visualises the
    PDF-upload-to-personalised-learning pipeline, and invites learners to
    create an account or sign in.
    """
    st.markdown(
        f"""
<div class=\"cb-hero-card-soft\">
    <div style=\"display:flex; align-items:center; gap:0.75rem; margin-bottom:1rem;\">
        {brand_logo_svg(40, dark_bg=True)}
        <div>
            <div style=\"font-family:'Newsreader',Georgia,serif; font-size:1.5rem; font-weight:800; color:{PALETTE['soft_white']}; letter-spacing:-0.01em;\">
                ConceptBridge AI
            </div>
            <div style=\"font-size:0.85rem; color:{PALETTE['warning_amber']}; font-weight:700; letter-spacing:0.05em;\">
                Every Concept Has a Connection.
            </div>
        </div>
    </div>
    <h1 style=\"font-family:'Newsreader',Georgia,serif; font-size:3rem; font-weight:800; color:{PALETTE['soft_white']}; margin:0 0 0.75rem 0; line-height:1.12;\">
        Understand what you learn.<br/>
        Discover what you miss.<br/>
        Improve with confidence.
    </h1>
    <p style=\"font-size:1.1rem; color:{PALETTE['frost_silver']}; margin:0 0 1.5rem 0; max-width:620px; line-height:1.6;\">
        Most students finish a chapter without knowing which concepts they actually
        grasped. ConceptBridge AI maps every concept in your study material, runs a
        diagnostic quiz, pinpoints your knowledge gaps, and tells you exactly what to
        study next — all from your own PDF, with no external AI calls.
    </p>
    <div style=\"display:flex; gap:0.75rem; flex-wrap:wrap;\">
        <button style=\"background:{PALETTE['warning_amber']}; color:#141C24; border:none; border-radius:10px; padding:0.8rem 1.5rem; font-weight:800; font-size:0.95rem; cursor:pointer;\">
            Get Started →
        </button>
        <button style=\"background:{PALETTE['deep_charcoal']}; color:{PALETTE['frost_silver']}; border:1px solid {PALETTE['border_strong']}; border-radius:10px; padding:0.8rem 1.5rem; font-weight:700; font-size:0.95rem; cursor:pointer;\">
            Student Dashboard
        </button>
    </div>
</div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        f"""
<div style=\"margin-top:1.1rem;\">
    <div class=\"cb-section-label\">How It Works</div>
    <div class=\"cb-section-heading\">From Upload to Personalised Learning</div>
</div>
        """,
        unsafe_allow_html=True,
    )

    steps = [
        (
            "1",
            "Upload PDF",
            "Upload your lecture notes, textbook chapter, or study material "
            "(PDF, up to 25 MB).",
        ),
        (
            "2",
            "Text Extraction",
            "PyMuPDF extracts selectable text page by page, preserving page "
            "numbers, headings, and paragraphs — no LLM, no external APIs.",
        ),
        (
            "3",
            "Concept Identification",
            "A local TF-IDF-style engine identifies key concepts, topics, and "
            "prerequisite connections directly from your document.",
        ),
        (
            "4",
            "Diagnostic Quiz",
            "Take a document-grounded fill-in-the-blank quiz generated from "
            "your own extracted sentences.",
        ),
        (
            "5",
            "Gap Detection",
            "Quiz results reveal which concepts fall below your mastery target "
            "— your precise knowledge gaps.",
        ),
        (
            "6",
            "Personalised Learning",
            "A prerequisite-ordered recovery plan points you at the exact pages "
            "and concepts to review next.",
        ),
    ]

    cols = st.columns(6, gap="medium")
    for col, (num, title, desc) in zip(cols, steps):
        with col:
            st.markdown(
                f"""
<div class=\"cb-step-chip\">
    <div class=\"cb-step-number\">{num}</div>
    <div class=\"cb-step-title\">{html.escape(title)}</div>
    <div class=\"cb-step-desc\">{html.escape(desc)}</div>
</div>
                """,
                unsafe_allow_html=True,
            )
            if num < "6":
                st.markdown(
                    "<div style=\"text-align:center; color:#8996A5; font-size:1.4rem; margin:0.45rem 0;\">→</div>",
                    unsafe_allow_html=True,
                )

    st.markdown("<div style='height:1.1rem;'></div>", unsafe_allow_html=True)
    st.markdown(
        f"""
<div style=\"margin-bottom:0.5rem;\">
    <div class=\"cb-section-label\">What You Get</div>
    <div class=\"cb-section-heading\">Built for Real Learning, Not Just Reading</div>
</div>
        """,
        unsafe_allow_html=True,
    )

    features = [
        ("📄", "PDF Upload & Validation",
         "File-size checks, page counting, empty-page detection, and scanned-PDF "
         "detection with clear error messages."),
        ("🔍", "Offline Text Extraction",
         "Page-by-page selectable-text extraction using PyMuPDF and Python "
         "regular expressions — zero LLM calls, zero external APIs."),
        ("🧩", "Concept Mapping",
         "Automatic heading, keyword, and topic-candidate identification with "
         "page-number preservation and a NetworkX prerequisite graph."),
        ("📝", "Diagnostic Quizzes",
         "Real fill-in-the-blank questions generated from your document's own "
         "sentences, graded against actual extracted text."),
        ("⚠️", "Knowledge-Gap Detection",
         "Mastery tracking per concept with gap detection against your target "
         "threshold and a recovery roadmap."),
        ("🎯", "Personalised Recovery",
         "Prerequisite-ordered study steps that tell you exactly which pages "
         "and concepts to revisit first."),
    ]

    feat_cols = st.columns(3, gap="large")
    for idx, (icon, title, desc) in enumerate(features):
        with feat_cols[idx % 3]:
            st.markdown(
                f"""
<div class=\"cb-card\" style=\"height:100%;\">
    <div style=\"font-size:1.5rem; margin-bottom:0.55rem;\">{html.escape(icon)}</div>
    <div style=\"font-weight:800; font-size:1.05rem; color:{PALETTE['soft_white']}; margin-bottom:0.35rem; line-height:1.3;\">{html.escape(title)}</div>
    <div style=\"color:{PALETTE['cool_steel_gray']}; font-size:0.88rem; line-height:1.55;\">{html.escape(desc)}</div>
</div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("<div style='height:1.1rem;'></div>", unsafe_allow_html=True)
    st.markdown(
        f"""
<div class=\"cb-card\">
    <div style=\"display:flex; gap:1rem; align-items:flex-start;\">
        <div style=\"font-size:2.2rem;\">🎓</div>
        <div>
            <div style=\"font-weight:800; font-size:1.15rem; color:{PALETTE['soft_white']}; margin-bottom:0.3rem;\">
                About ConceptBridge AI
            </div>
            <div style=\"color:{PALETTE['frost_silver']}; font-size:0.92rem; line-height:1.6;\">
                Built by <b>Team NeuroNova</b> from the <b>Bapuji Institute of Engineering and Technology,
                Davanagere</b> for <b>IGNITRON 2K26 – CODERUSH</b>. Our domain is AI for Education and
                Smart Learning: helping students discover the concepts they have missed, so no gap
                goes unnoticed after the exam.
            </div>
        </div>
    </div>
</div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("<div style='height:1.1rem;'></div>", unsafe_allow_html=True)
    c1, c2, c3 = st.columns([1, 1.4, 1])
    with c2:
        if st.button("Get Started — Create or Sign In to Your Account →", type="primary", width="stretch"):
            st.session_state["landing_shown"] = True
            st.rerun()
    st.markdown(
        f"<div style='text-align:center; color:{PALETTE['cool_steel_gray']}; font-size:0.86rem; margin-top:0.6rem;'>"
        "Already have an account? Sign in to open your <b>Student Dashboard</b> and track your concept mastery.</div>",
        unsafe_allow_html=True,
    )


def render_dashboard_page(navigate_to: Callable[[str], None]) -> None:
    """Render the editorial ConceptBridge AI Dashboard."""
    user = st.session_state.get("auth_user") or {}
    doc = st.session_state.get("document")
    concepts = st.session_state.get("concepts", [])
    mastery_map: Dict[str, float] = st.session_state.get("mastery_map", {})
    quiz_history: List[dict] = st.session_state.get("quiz_history", [])
    recovered_set: set[str] = st.session_state.get("recovered_concepts", set())
    threshold = float(st.session_state.get("mastery_threshold", 70.0))

    user_name = html.escape(user.get("full_name", "Learner"))
    user_lang = html.escape(user.get("preferred_language", "English"))

    st.markdown(
        f"""
<div class="cb-hero-card">
    <div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:0.75rem; margin-bottom:0.85rem;">
        <div style="display:flex; align-items:center; gap:0.65rem;">
            {brand_logo_svg(36, dark_bg=True)}
            <span class="cb-pill cb-pill-sand-dark">Learner: {user_name}</span>
            <span class="cb-pill cb-pill-sand-dark">Language: {user_lang}</span>
        </div>
        <span style="font-size:0.8rem; color:#D5A66B; font-weight:600;">Every Concept Has a Connection</span>
    </div>
    <h1 style="font-family:'Newsreader',Georgia,serif; font-size:2.2rem; font-weight:700; color:#FFFFFF; margin:0 0 0.35rem 0;">
        Welcome to ConceptBridge AI
    </h1>
    <p style="font-size:1rem; color:#E8E4D9; margin:0; max-width:700px;">
        Your knowledge. Your progress. Your personalized learning journey.
    </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    qa1, qa2, qa3, qa4 = st.columns(4, gap="medium")
    with qa1:
        if st.button("Upload Study Material", type="primary", width="stretch"):
            navigate_to("Upload Study Material")
    with qa2:
        if st.button("Open Study Reader", type="secondary", width="stretch"):
            navigate_to("Study Reader")
    with qa3:
        if st.button("Interactive Concept Map", type="secondary", width="stretch"):
            navigate_to("Concept Analysis")
    with qa4:
        if st.button("Diagnostic Quiz", type="secondary", width="stretch"):
            navigate_to("Diagnostic Quiz")

    st.markdown("<div style='height:0.6rem;'></div>", unsafe_allow_html=True)

    docs_analyzed = int(user.get("docs_analyzed", 1 if doc else 0))
    if doc and docs_analyzed == 0:
        docs_analyzed = 1

    gaps_detected = sum(
        1 for c, score in mastery_map.items() if score < threshold and c not in recovered_set
    )
    if mastery_map:
        eff_scores = [
            100.0 if (c in recovered_set and s < threshold) else s
            for c, s in mastery_map.items()
        ]
        progress_str = f"{sum(eff_scores) / len(eff_scores):.0f}%"
        progress_sub = f"{len(mastery_map)} concept(s) evaluated"
        gaps_sub = f"Below {threshold:.0f}% target" if gaps_detected else "No active gaps remaining"
    else:
        progress_str = "0%"
        progress_sub = "Complete Diagnostic Quiz to measure"
        gaps_sub = "Awaiting Diagnostic Quiz"

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        render_metric_card(
            "Documents Analyzed",
            str(docs_analyzed),
            doc.filename if doc else "No document loaded yet",
            border_color="#D5A66B",
        )
    with c2:
        render_metric_card(
            "Concepts Identified",
            str(len(concepts)),
            "Extracted from your PDF" if concepts else "Upload PDF to extract",
            border_color="#142C3A",
        )
    with c3:
        render_metric_card(
            "Knowledge Gaps Detected",
            str(gaps_detected),
            gaps_sub,
            border_color="#78958A",
        )
    with c4:
        render_metric_card(
            "Learning Progress",
            progress_str,
            progress_sub,
            border_color="#D5A66B",
        )

    viz_left, viz_right = st.columns(2, gap="large")
    with viz_left:
        st.markdown(
            '<div class="cb-section-label">Diagnostic Insight</div>'
            '<div class="cb-section-heading" style="font-size:1.3rem;">Knowledge-Gap Visualization</div>',
            unsafe_allow_html=True,
        )
        if mastery_map:
            gap_df = pd.DataFrame(
                [
                    {
                        "Concept": k,
                        "Mastery (%)": 100.0 if (k in recovered_set and v < threshold) else v,
                        "Status": "Mastered / Improved"
                        if (v >= threshold or k in recovered_set)
                        else "Knowledge Gap",
                    }
                    for k, v in mastery_map.items()
                ]
            )
            fig_gap = px.bar(
                gap_df,
                x="Concept",
                y="Mastery (%)",
                color="Status",
                color_discrete_map={
                    "Mastered / Improved": PALETTE["muted_sage"],
                    "Knowledge Gap": PALETTE["warning_amber"],
                },
            )
            fig_gap.add_hline(y=threshold, line_dash="dot", line_color=PALETTE["midnight_charcoal"])
            fig_gap.update_layout(yaxis_range=[0, 108])
            _apply_plotly_theme(fig_gap, height=295)
            st.plotly_chart(fig_gap, width="stretch")
        elif concepts:
            imp_df = pd.DataFrame(
                [{"Concept": c.name, "Importance": c.score} for c in concepts[:8]]
            )
            fig_imp = px.bar(
                imp_df,
                x="Importance",
                y="Concept",
                orientation="h",
                title="Identified Concepts (Take Quiz to Detect Gaps)",
            )
            fig_imp.update_traces(marker_color=PALETTE["midnight_charcoal"])
            fig_imp.update_layout(yaxis=dict(autorange="reversed"))
            _apply_plotly_theme(fig_imp, height=295)
            st.plotly_chart(fig_imp, width="stretch")
        else:
            st.markdown(
                """
<div class="cb-card">
    <h4 style="margin:0 0 0.35rem 0; color:#F3F5F7;">Ready for Real Document Analysis</h4>
    <p style="margin:0; color:#D5DCE3; font-size:0.9rem; line-height:1.55;">
        ConceptBridge AI displays only genuine metrics from your uploaded materials and quiz attempts.
        Upload a PDF to populate your knowledge-gap chart.
    </p>
</div>
                """,
                unsafe_allow_html=True,
            )

    with viz_right:
        st.markdown(
            '<div class="cb-section-label">Trajectory</div>'
            '<div class="cb-section-heading" style="font-size:1.3rem;">Learning Progress Chart</div>',
            unsafe_allow_html=True,
        )
        if quiz_history:
            hist_df = pd.DataFrame(quiz_history)
            fig_prog = px.area(
                hist_df,
                x="attempt",
                y="accuracy",
                markers=True,
                labels={"attempt": "Quiz Attempt", "accuracy": "Accuracy (%)"},
            )
            fig_prog.update_traces(
                line=dict(color=PALETTE["midnight_charcoal"], width=2.8),
                marker=dict(size=9, color=PALETTE["warning_amber"]),
                fillcolor="rgba(113, 150, 140, 0.22)",
            )
            fig_prog.update_layout(yaxis_range=[0, 108])
            _apply_plotly_theme(fig_prog, height=295)
            st.plotly_chart(fig_prog, width="stretch")
        else:
            st.markdown(
                """
<div class="cb-card">
    <h4 style="margin:0 0 0.35rem 0; color:#142C3A;">No Quiz Attempts Yet</h4>
    <p style="margin:0; color:#252B2A; opacity:0.8; font-size:0.9rem; line-height:1.55;">
        Complete your first Diagnostic Quiz to track mastery growth across study sessions.
    </p>
</div>
                """,
                unsafe_allow_html=True,
            )

    bot_left, bot_right = st.columns(2, gap="large")
    with bot_left:
        st.markdown(
            '<div class="cb-section-label">Guidance</div>'
            '<div class="cb-section-heading" style="font-size:1.3rem;">Recommended Next Steps</div>',
            unsafe_allow_html=True,
        )
        recs = _compute_recommended_steps(doc, concepts, mastery_map, recovered_set, threshold)
        for idx, rec in enumerate(recs):
            with st.container(border=True):
                r1, r2 = st.columns([2.2, 1.1])
                with r1:
                    st.markdown(f"**{rec['title']}**")
                    st.caption(rec["desc"])
                with r2:
                    if st.button(rec["btn"], key=f"dash_rec_{idx}", width="stretch"):
                        navigate_to(rec["page"])

    with bot_right:
        st.markdown(
            '<div class="cb-section-label">Timeline</div>'
            '<div class="cb-section-heading" style="font-size:1.3rem;">Recent Learning Activity</div>',
            unsafe_allow_html=True,
        )
        activities = get_user_activity(user["id"], limit=5) if user.get("id") else []
        if activities:
            for item in activities:
                ts_short = item["created_at"][:16].replace("T", " ")
                st.markdown(
                    f"""
<div class="cb-activity-row">
    <div>
        <div style="font-size:0.88rem; font-weight:700; color:#142C3A;">{html.escape(item['action'])}</div>
        <div style="font-size:0.8rem; color:#252B2A; opacity:0.82;">{html.escape(item['detail'])}</div>
    </div>
    <span style="font-size:0.72rem; color:#78958A; font-weight:600; white-space:nowrap;">{html.escape(ts_short)}</span>
</div>
                    """,
                    unsafe_allow_html=True,
                )
        else:
            st.info("Your study milestones will appear here as you learn.")


def render_upload_materials_page(navigate_to: Callable[[str], None]) -> None:
    """Render the PDF upload and processing page."""
    st.markdown(
        """
<div class="cb-hero-card" style="padding:1.65rem 1.85rem;">
    <span class="cb-pill cb-pill-sand-dark" style="margin-bottom:0.6rem;">Study Material Ingestion</span>
    <h1 style="font-family:'Newsreader',Georgia,serif; font-size:2rem; color:#FFFFFF; margin:0 0 0.35rem 0;">
        Start Understanding Your Knowledge
    </h1>
    <p style="color:#E8E4D9; font-size:0.96rem; margin:0; max-width:720px;">
        Upload your study material and let AI discover what you understand and what needs improvement.
    </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    uploaded = st.file_uploader(
        "Drag and drop your PDF study material here",
        type=["pdf"],
        key="upload_page_pdf_uploader",
    )

    if uploaded is not None:
        raw_bytes = uploaded.getvalue()
        file_sig = f"{uploaded.name}:{len(raw_bytes)}"
        already_analyzed = st.session_state.get("processed_file_sig") == file_sig

        size_ok, size_error = validate_file_size(raw_bytes)
        if not size_ok:
            st.error(size_error)

        c_info, c_btn = st.columns([1.45, 1.0], gap="large")
        with c_info:
            st.markdown(
                f"""
<div class="cb-card" style="padding:1.1rem 1.25rem;">
    <div class="cb-metric-label">File Information</div>
    <div style="font-size:1.05rem; font-weight:700; color:#F3F5F7; margin-bottom:0.25rem;">
        📄 {html.escape(uploaded.name)}
    </div>
    <div style="font-size:0.86rem; color:#D5DCE3; opacity:0.9;">
        Size: <strong>{_format_file_size(len(raw_bytes))}</strong> ·
        Status: <strong style="color:#71968C;">{'Analyzed ✓' if already_analyzed else 'Ready to Analyze'}</strong>
    </div>
</div>
                """,
                unsafe_allow_html=True,
            )
        with c_btn:
            st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
            analyze_clicked = st.button(
                "Analyze Document →" if not already_analyzed else "Re-Analyze Document",
                type="primary",
                width="stretch",
                disabled=not size_ok,
            )

        if analyze_clicked:
            with st.status("Analyzing study material...", expanded=True) as status_box:
                st.write("Reading PDF pages with PyMuPDF...")
                ok = _analyze_pdf_bytes(raw_bytes, uploaded.name)
                if ok:
                    d = st.session_state["document"]
                    cs = st.session_state["concepts"]
                    st.write(f"Extracted {d.page_count} pages ({d.word_count:,} words) and {len(cs)} concepts.")
                    status_box.update(label="Analysis complete!", state="complete")
                else:
                    status_box.update(label="Processing failed", state="error")

    doc = st.session_state.get("document")
    concepts = st.session_state.get("concepts", [])

    if doc is None:
        st.info("Upload a `.pdf` file above and click **Analyze Document →** to open the Study Reader and Concept Map.")
        return

    st.markdown("<div style='height:0.75rem;'></div>", unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        render_metric_card("Document", f"{doc.page_count} Pages", doc.filename, "#D5A66B", "amber")
    with m2:
        render_metric_card("Words Extracted", f"{doc.word_count:,}", "Clean readable text", "#8996A5", "steel")
    with m3:
        render_metric_card("Sentences", f"{doc.sentence_count:,}", "Indexed for Q&A & quizzes", "#71968C", "sage")
    with m4:
        render_metric_card("Concepts Mapped", str(len(concepts)), f"~{doc.reading_minutes} min read", "#D5A66B", "amber")

    st.markdown("<div style='height:0.75rem;'></div>", unsafe_allow_html=True)
    st.markdown(
        f"""
<div class=\"cb-section-label\">Extraction Status</div>
<div class=\"cb-section-heading\" style=\"font-size:1.3rem;\">Document Structure &amp; Preview</div>
<div class=\"cb-card\" style=\"padding:1rem 1.2rem;\">
    <div style=\"display:flex; align-items:center; gap:0.75rem; margin-bottom:0.7rem;\">
        <span style=\"font-size:1.1rem;\">✓</span>
        <div>
            <div style=\"font-weight:800; color:#F3F5F7;\">Extraction complete — offline, no LLM used</div>
            <div style=\"font-size:0.82rem; color:#8996A5;\">PyMuPDF · {doc.page_count} page(s) · {doc.word_count:,} words · {doc.sentence_count:,} sentences indexed</div>
        </div>
    </div>
</div>
        """,
        unsafe_allow_html=True,
    )

    es1, es2 = st.columns(2, gap="large")
    with es1:
        st.markdown(
            '<div class="cb-section-label" style="font-size:0.68rem;">Pages</div>',
            unsafe_allow_html=True,
        )
        empty_pages = doc.empty_pages or []
        headings = doc.headings or []
        st.markdown(
            f"""
<div class=\"cb-card\" style=\"padding:0.9rem 1rem;\">
    <div style=\"font-weight:700; color:#F3F5F7; margin-bottom:0.4rem;\">Page-by-page text preview</div>
    {''.join(f'''<div style=\"border-bottom:1px solid {PALETTE['border_subtle']}; padding:0.4rem 0; font-size:0.82rem; color:#D5DCE3;\">
        <strong style=\"color:{'#D5A66B' if pp['empty'] else '#71968C'};\">p.{pp['page']}</strong>
        &nbsp; <span style=\"color:#8996A5;\">({pp['word_count']} words)</span>
        <div style=\"margin-top:0.2rem; color:#8996A5; font-size:0.78rem;\">{html.escape(pp['preview'])}</div>
    </div>''' for pp in (doc.preview_pages or [])[:8])}
    {f'<div style=\"font-size:0.8rem; color:#D5A66B;\">⚠ {len(empty_pages)} page(s) with no selectable text: {", ".join(str(p) for p in empty_pages)}</div>' if empty_pages else ''}
</div>
            """,
            unsafe_allow_html=True,
        )
    with es2:
        st.markdown(
            '<div class="cb-section-label" style="font-size:0.68rem;">Structure</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f"""
<div class=\"cb-card\" style=\"padding:0.9rem 1rem;\">
    <div style=\"font-weight:700; color:#F3F5F7; margin-bottom:0.4rem;\">Detected headings &amp; topic candidates</div>
    {''.join(f'''<div style=\"padding:0.3rem 0; font-size:0.84rem; color:#D5DCE3;\">
        <span style=\"color:#8996A5;\">L{hl['level']} · p.{hl['page']}</span>
        &nbsp; {html.escape(hl['text'])}
    </div>''' for hl in headings[:10])}
    {f'<div style=\"font-size:0.8rem; color:#8996A5;\">Showing first 10 of {len(headings)} detected headings.</div>' if len(headings) > 10 else (f'<div style=\"font-size:0.8rem; color:#8996A5;\">{len(headings)} heading(s) detected.</div>' if headings else '<div style="font-size:0.8rem; color:#8996A5;">No clear headings detected.</div>')}
</div>
            """,
            unsafe_allow_html=True,
        )

    nav1, nav2, nav3 = st.columns(3, gap="medium")
    with nav1:
        if st.button("Open Intelligent Study Reader →", type="primary", width="stretch"):
            navigate_to("Study Reader")
    with nav2:
        if st.button("Open Interactive Concept Map →", type="secondary", width="stretch"):
            navigate_to("Concept Analysis")
    with nav3:
        if st.button("Take Diagnostic Quiz →", type="secondary", width="stretch"):
            navigate_to("Diagnostic Quiz")


def _highlight_html(text: str, terms: List[str], search_query: str = "") -> str:
    """Safely highlight important concept terms and search matches in reader text."""
    escaped = html.escape(text)
    targets = [t for t in terms if len(t) >= 3]
    if search_query.strip():
        targets.insert(0, search_query.strip())

    # Sort longest first so multi-word concepts match cleanly
    unique_targets = sorted(set(targets), key=len, reverse=True)[:12]
    for term in unique_targets:
        pattern = re.compile(rf"({re.escape(html.escape(term))})", re.IGNORECASE)
        escaped = pattern.sub(r'<span class="cb-reader-highlight">\1</span>', escaped)
    return escaped


def render_study_reader_page(navigate_to: Callable[[str], None]) -> None:
    """Render the split-pane Intelligent Study Reader + Smart Suggestion System."""
    doc = st.session_state.get("document")
    concepts = st.session_state.get("concepts", [])
    graph = st.session_state.get("concept_graph")
    mastery_map = st.session_state.get("mastery_map", {})
    threshold = float(st.session_state.get("mastery_threshold", 70.0))
    user = st.session_state.get("auth_user") or {}

    st.markdown(
        '<div class="cb-section-label">Intelligent Reading Workspace</div>'
        '<div class="cb-section-heading">Study Reader &amp; Contextual AI Assistant</div>',
        unsafe_allow_html=True,
    )

    if doc is None:
        st.warning("Upload and analyze a PDF first to open the Intelligent Study Reader.")
        if st.button("Go to Upload Study Material →", type="primary"):
            navigate_to("Upload Study Material")
        return

    current_page = int(st.session_state.get("reader_page", 1))
    current_page = max(1, min(current_page, doc.page_count))
    st.session_state["reader_page"] = current_page

    visited = set(st.session_state.get("visited_pages", set()))
    visited.add(current_page)
    st.session_state["visited_pages"] = visited

    page_obj = doc.pages[current_page - 1]
    paragraphs = get_page_paragraphs(page_obj.text)
    if not paragraphs:
        paragraphs = ["(This page has no selectable text.)"]

    # Language selector synced with user preference
    default_lang = st.session_state.get(
        "reader_language",
        user.get("preferred_language", "English"),
    )
    if default_lang not in SUPPORTED_LANGUAGES:
        default_lang = "English"

    left_pane, right_pane = st.columns([1.08, 1.0], gap="large")

    # ---------------- LEFT SECTION: PDF READER ----------------
    with left_pane:
        st.markdown(
            f"**Document:** `{doc.filename}` · Page **{current_page}** of **{doc.page_count}** "
            f"· Pages explored: **{len(visited)}/{doc.page_count}**"
        )

        # Page navigation & Zoom controls
        nav_c1, nav_c2, nav_c3, zoom_c = st.columns([0.8, 1.1, 0.8, 1.4])
        with nav_c1:
            if st.button("← Prev", disabled=(current_page <= 1), width="stretch", key="reader_prev"):
                st.session_state["reader_page"] = current_page - 1
                st.rerun()
        with nav_c2:
            chosen_page = st.selectbox(
                "Page",
                options=list(range(1, doc.page_count + 1)),
                index=current_page - 1,
                label_visibility="collapsed",
                key="reader_page_select",
            )
            if chosen_page != current_page:
                st.session_state["reader_page"] = chosen_page
                st.rerun()
        with nav_c3:
            if st.button("Next →", disabled=(current_page >= doc.page_count), width="stretch", key="reader_next"):
                st.session_state["reader_page"] = current_page + 1
                st.rerun()
        with zoom_c:
            zoom_level = st.slider(
                "Zoom",
                min_value=1.0,
                max_value=2.2,
                value=float(st.session_state.get("reader_zoom", 1.3)),
                step=0.2,
                label_visibility="collapsed",
            )
            st.session_state["reader_zoom"] = zoom_level

        # Search within document + Highlight toggle
        s_col1, s_col2 = st.columns([1.7, 1.0])
        with s_col1:
            search_query = st.text_input(
                "Search within document",
                placeholder="Search any keyword or concept...",
                key="reader_search_query",
            )
        with s_col2:
            st.markdown("<div style='height:1.7rem;'></div>", unsafe_allow_html=True)
            highlight_on = st.checkbox("Highlight important text", value=True, key="reader_highlight")

        if search_query.strip():
            hits = search_document_pages(doc, search_query)
            if hits:
                with st.expander(f"Search matches ({len(hits)} page(s))", expanded=True):
                    for hit in hits[:5]:
                        hc1, hc2 = st.columns([3, 1])
                        with hc1:
                            st.markdown(f"**Page {hit['page']}** ({hit['count']} hit(s)): ...{hit['snippet']}...")
                        with hc2:
                            if st.button(f"Go p.{hit['page']}", key=f"jump_hit_{hit['page']}"):
                                st.session_state["reader_page"] = hit["page"]
                                st.rerun()
            else:
                st.caption("No matches found for that search term in the PDF.")

        # Render real PDF page view if PDF bytes exist, plus interactive paragraph selector
        pdf_bytes = st.session_state.get("pdf_bytes")
        page_img = render_pdf_page_image(pdf_bytes, current_page, zoom=zoom_level)
        if page_img is not None:
            view_mode = st.radio(
                "Reader View",
                options=["Rendered PDF + Highlighted Text", "Highlighted Text Only"],
                horizontal=True,
                key="reader_view_mode",
            )
            if view_mode == "Rendered PDF + Highlighted Text":
                # Scale display width softly with zoom while keeping responsive
                display_width = int(420 * (zoom_level / 1.3))
                st.image(page_img, caption=f"Page {current_page} (Zoom {zoom_level:.1f}x)", width=min(display_width, 760))

        # Paragraph selector for contextual AI assistant
        para_options = [
            f"Paragraph {i + 1}: {p[:65]}..." if len(p) > 65 else f"Paragraph {i + 1}: {p}"
            for i, p in enumerate(paragraphs)
        ]
        selected_para_idx = st.selectbox(
            "Select paragraph for AI learning assistant",
            options=list(range(len(paragraphs))),
            format_func=lambda idx: para_options[idx],
            key=f"para_select_p{current_page}",
        )
        selected_paragraph = paragraphs[selected_para_idx]

        # Display page text with optional highlighting of key concepts & search query
        concept_terms = [c.canonical for c in concepts]
        rendered_paras = []
        for idx, para in enumerate(paragraphs):
            formatted = (
                _highlight_html(para, concept_terms, search_query)
                if highlight_on
                else html.escape(para)
            )
            border_style = (
                "border-left:4px solid #D5A66B; padding-left:0.75rem; background:#171C22; border-radius:6px; padding-top:0.35rem; padding-bottom:0.35rem;"
                if idx == selected_para_idx
                else ""
            )
            rendered_paras.append(f'<p style="margin-bottom:0.85rem; {border_style}">{formatted}</p>')

        st.markdown(
            f'<div class="cb-reader-box">{"".join(rendered_paras)}</div>',
            unsafe_allow_html=True,
        )

    # ---------------- RIGHT SECTION: SMART SUGGESTIONS + 9-PART ASSISTANT ----------------
    with right_pane:
        lang_col1, lang_col2 = st.columns([1.4, 1.0])
        with lang_col1:
            st.markdown(
                '<div class="cb-section-label">Contextual AI Assistant</div>'
                '<div style="font-weight:700; font-size:1.12rem; color:#F3F5F7;">Guided Reading Support</div>',
                unsafe_allow_html=True,
            )
        with lang_col2:
            chosen_lang = st.selectbox(
                "Explanation Language",
                options=list(SUPPORTED_LANGUAGES),
                index=list(SUPPORTED_LANGUAGES).index(default_lang),
                key="reader_language",
            )

        # Smart Suggestion Panel (Step 6)
        dismissed_ids = set(st.session_state.get("dismissed_suggestions", set()))
        smart_sugs = generate_smart_suggestions(
            page_number=current_page,
            paragraph_text=selected_paragraph,
            concepts=concepts,
            graph=graph,
            mastery_map=mastery_map,
            dismissed_ids=dismissed_ids,
            threshold=threshold,
            language=chosen_lang,
        )
        if smart_sugs:
            st.markdown("**Smart Reading Suggestions**")
            for sug in smart_sugs:
                st.markdown(
                    f"""
<div class="cb-suggestion-card">
    <div style="font-weight:700; font-size:0.9rem; color:#F3F5F7;">{html.escape(sug['text'])}</div>
    <div style="font-size:0.8rem; color:#8996A5;">{html.escape(sug['detail'])}</div>
</div>
                    """,
                    unsafe_allow_html=True,
                )
                sb1, sb2 = st.columns([2, 1])
                with sb1:
                    if st.button(sug["btn_label"], key=f"sug_act_{sug['id']}", width="stretch"):
                        if sug["action_type"] == "jump_page":
                            st.session_state["reader_page"] = int(sug["target"])
                            st.rerun()
                        elif sug["action_type"] == "nav":
                            navigate_to(str(sug["target"]))
                        else:
                            st.session_state["reader_focus_section"] = str(sug["target"])
                with sb2:
                    if st.button("Dismiss", key=f"sug_dis_{sug['id']}", width="stretch"):
                        dismissed_ids.add(sug["id"])
                        st.session_state["dismissed_suggestions"] = dismissed_ids
                        st.rerun()

        analysis = analyze_reading_paragraph(
            doc=doc,
            page_number=current_page,
            paragraph_text=selected_paragraph,
            concepts=concepts,
            graph=graph,
            language=chosen_lang,
        )
        labels = analysis["labels"]
        focus_sec = st.session_state.get("reader_focus_section", "simplify")

        with st.expander(labels["simplify"], expanded=(focus_sec == "simplify")):
            st.caption(labels["simplify_intro"])
            for b in analysis["simplified_bullets"]:
                st.markdown(f"- {b}")
            if analysis["concept_defs"]:
                st.markdown("**Document Definitions:**")
                for d_line in analysis["concept_defs"]:
                    st.markdown(f"- {d_line}")

        with st.expander(labels["important"], expanded=True):
            st.caption(f"{labels['important_intro']} (Page {current_page})")
            for pt in analysis["important_points"]:
                st.markdown(f"- {pt}")

        with st.expander(labels["example"], expanded=(focus_sec == "example")):
            if analysis["pdf_examples"]:
                st.caption(labels["example_found"])
                for ex in analysis["pdf_examples"]:
                    st.markdown(f"- {ex}")
            else:
                st.caption(labels["example_fallback"])
                if analysis["active_concepts"]:
                    c0 = analysis["active_concepts"][0]
                    st.markdown(
                        f"- Focus on how **{c0.name}** works in this context on **Page {c0.definition_page}**: "
                        f"*{c0.definition_sentence}*"
                    )

        with st.expander(labels["related"], expanded=(focus_sec == "related")):
            if analysis["related_items"]:
                for idx_r, rel in enumerate(analysis["related_items"]):
                    rc1, rc2 = st.columns([2.6, 1])
                    with rc1:
                        st.markdown(f"**{rel['name']}** — {rel['relation']} *(Page {rel['page']})*")
                    with rc2:
                        if st.button(f"p.{rel['page']}", key=f"rel_jump_{idx_r}_{rel['name']}"):
                            st.session_state["reader_page"] = rel["page"]
                            st.rerun()
            else:
                st.write("No additional connected concepts found for this paragraph.")

        with st.expander(labels["check"], expanded=(focus_sec == "check")):
            qs = analysis["check_questions"]
            if qs:
                for q in qs:
                    st.markdown(f"**Q{q.qid}** *(Page {q.source_page})*: {q.prompt}")
                    ans = st.radio(
                        f"Choose answer for quick check {q.qid}",
                        options=q.options,
                        index=None,
                        key=f"reader_qc_{current_page}_{q.qid}",
                    )
                    if ans is not None:
                        if ans == q.correct_answer:
                            st.success(f"Correct! — \"{q.explanation}\"")
                        else:
                            st.warning(f"Expected **{q.correct_answer}** (Page {q.source_page}).")
            else:
                st.info("Select a paragraph with richer definitions or open the full Diagnostic Quiz.")

        with st.expander(labels["mistakes"], expanded=False):
            for m in analysis["common_mistakes"]:
                st.markdown(f"- {m}")

        with st.expander(labels["next"], expanded=False):
            for s in analysis["learning_suggestions"]:
                st.markdown(f"- {s}")

        with st.expander(labels["doubt"], expanded=True):
            doubt_q = st.text_input(
                "Ask a question about your uploaded study material",
                placeholder="e.g., Why does overfitting happen?",
                key="reader_doubt_input",
            )
            if st.button("Find Answer in Document", type="primary", key="reader_doubt_btn"):
                if not doubt_q.strip():
                    st.warning("Please type your doubt first.")
                else:
                    ans_data = answer_student_doubt(doc, doubt_q, concepts, language=chosen_lang)
                    if ans_data["found"]:
                        st.success(ans_data["message"])
                        for match in ans_data["matches"]:
                            st.markdown(f"- **Page {match['page']}:** {match['text']}")
                        if user.get("id"):
                            log_user_activity(user["id"], "Asked Doubt", f"'{doubt_q[:50]}' in {doc.filename}")
                    else:
                        st.info(ans_data["message"])
                        st.write("Available concepts:", ", ".join(ans_data["suggested_concepts"]))


def render_concept_analysis_page(navigate_to: Callable[[str], None]) -> None:
    """Render Step 7: Interactive Concept Map with clickable concept inspector."""
    st.markdown(
        '<div class="cb-section-label">Knowledge Network</div>'
        '<div class="cb-section-heading">Interactive Concept Map</div>',
        unsafe_allow_html=True,
    )

    doc = st.session_state.get("document")
    concepts = st.session_state.get("concepts", [])
    graph = st.session_state.get("concept_graph")
    mastery_map = st.session_state.get("mastery_map", {})
    recovered_set = st.session_state.get("recovered_concepts", set())
    threshold = float(st.session_state.get("mastery_threshold", 70.0))

    if doc is None or not concepts:
        st.warning("Upload and analyze a PDF first to view the Interactive Concept Map.")
        if st.button("Go to Upload Study Material →", type="primary"):
            navigate_to("Upload Study Material")
        return

    st.markdown(
        '<div style="display:flex; flex-wrap:wrap; gap:0.5rem; margin-bottom:0.75rem;">'
        '<span class="cb-pill cb-pill-dark">Deep Charcoal: Core Concept</span>'
        '<span class="cb-pill cb-pill-amber">Warning Amber: Key Hub / Gap</span>'
        '<span class="cb-pill cb-pill-sage">Muted Sage: Mastered (70%+)</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    fig = build_concept_graph_figure(graph, mastery_map=mastery_map or None)
    st.plotly_chart(fig, width="stretch")

    st.markdown("**Select a Concept Node to Inspect:**")
    # Clickable concept node selector row + dropdown for full accessibility
    selected_name = st.session_state.get("selected_map_concept", concepts[0].name)
    if selected_name not in [c.name for c in concepts]:
        selected_name = concepts[0].name

    btn_cols = st.columns(min(4, len(concepts)))
    for idx, c in enumerate(concepts[:8]):
        with btn_cols[idx % len(btn_cols)]:
            is_gap = c.name in mastery_map and mastery_map[c.name] < threshold and c.name not in recovered_set
            label = f"{'⚠ ' if is_gap else ''}{c.name}"
            if st.button(label, key=f"node_btn_{c.name}", width="stretch"):
                st.session_state["selected_map_concept"] = c.name
                selected_name = c.name

    selected_name = st.selectbox(
        "Or choose any concept node",
        options=[c.name for c in concepts],
        index=[c.name for c in concepts].index(selected_name),
        key="map_concept_dropdown",
    )
    st.session_state["selected_map_concept"] = selected_name

    c_obj = next(c for c in concepts if c.name == selected_name)
    prereqs = list(graph.predecessors(c_obj.name)) if graph and c_obj.name in graph else []
    related = list(graph.successors(c_obj.name)) if graph and c_obj.name in graph else []

    with st.container(border=True):
        st.markdown(f"### {c_obj.name}")
        n1, n2, n3 = st.columns(3)
        with n1:
            render_metric_card("Importance Score", f"{c_obj.score:.0f}/100", f"Appears {c_obj.frequency} time(s)", "#D5A66B")
        with n2:
            render_metric_card("Prerequisites", str(len(prereqs)), ", ".join(prereqs) if prereqs else "Foundational topic", "#8996A5")
        with n3:
            m_val = f"{mastery_map[c_obj.name]:.0f}%" if c_obj.name in mastery_map else "Untested"
            render_metric_card("Current Mastery", m_val, f"First introduced on Page {c_obj.first_page}", "#71968C")

        st.markdown(f"**Simple Explanation (Page {c_obj.definition_page}):** {c_obj.definition_sentence}")
        if related:
            st.markdown(f"**Related / Next Topics:** {', '.join(related)}")

        # Recommended learning activity for this node
        if c_obj.name in mastery_map and mastery_map[c_obj.name] < threshold and c_obj.name not in recovered_set:
            rec_text = f"Recommended Learning Activity: Review Page {c_obj.definition_page} in Study Reader and complete Step for '{c_obj.name}' in Learning Recovery Plan."
        else:
            rec_text = f"Recommended Learning Activity: Read Page {c_obj.first_page} in Study Reader and verify understanding in Diagnostic Quiz."
        st.info(rec_text)

        act1, act2 = st.columns(2)
        with act1:
            if st.button(f"Read Page {c_obj.first_page} in Study Reader →", type="primary", width="stretch"):
                st.session_state["reader_page"] = c_obj.first_page
                navigate_to("Study Reader")
        with act2:
            if st.button("Test in Diagnostic Quiz →", type="secondary", width="stretch"):
                navigate_to("Diagnostic Quiz")


def render_diagnostic_quiz_page(navigate_to: Callable[[str], None]) -> None:
    """Render the real PDF-grounded Diagnostic Quiz page."""
    st.markdown(
        '<div class="cb-section-label">Knowledge Assessment</div>'
        '<div class="cb-section-heading">Diagnostic Quiz</div>',
        unsafe_allow_html=True,
    )

    doc = st.session_state.get("document")
    concepts = st.session_state.get("concepts", [])

    if doc is None or len(concepts) < 2:
        st.warning("Upload and analyze a PDF first (with at least 2 concepts) to generate diagnostic questions.")
        if st.button("Go to Upload Study Material →", type="primary"):
            navigate_to("Upload Study Material")
        return

    st.write(f"Questions are grounded directly in **{doc.filename}** with page citations.")

    ctrl1, ctrl2 = st.columns([2, 1])
    with ctrl1:
        if len(concepts) <= 2:
            num_q = len(concepts)
            st.info(f"Generating {num_q} diagnostic questions from your extracted concepts.")
        else:
            max_q = min(10, len(concepts))
            num_q = st.slider(
                "Number of diagnostic questions",
                min_value=2,
                max_value=max_q,
                value=min(6, max_q),
            )
    with ctrl2:
        st.markdown("<div style='height:1.65rem;'></div>", unsafe_allow_html=True)
        regenerate = st.button("Generate New Question Set", width="stretch")

    if (
        regenerate
        or not st.session_state.get("quiz_questions")
        or st.session_state.get("quiz_num_q") != num_q
    ):
        if regenerate:
            st.session_state["quiz_seed"] = st.session_state.get("quiz_seed", 42) + 1
        questions = generate_diagnostic_quiz(
            concepts,
            num_questions=num_q,
            seed=st.session_state.get("quiz_seed", 42),
        )
        st.session_state["quiz_questions"] = questions
        st.session_state["quiz_num_q"] = num_q
        st.session_state["latest_quiz_result"] = None

    questions = st.session_state.get("quiz_questions", [])
    if not questions:
        st.error("Could not generate questions from this PDF's sentences.")
        return

    with st.form("diagnostic_quiz_form"):
        user_answers: Dict[int, str] = {}
        for q in questions:
            st.markdown(f"**Question {q.qid}** *(Source: Page {q.source_page})*")
            st.markdown(f"> {q.prompt}")
            choice = st.radio(
                f"Select the missing concept for Question {q.qid}",
                options=q.options,
                index=None,
                key=f"quiz_q_{q.qid}_{st.session_state.get('quiz_seed', 42)}",
            )
            if choice is not None:
                user_answers[q.qid] = choice
            st.divider()

        submitted = st.form_submit_button("Submit Diagnostic Quiz", type="primary")

    if submitted:
        result = grade_quiz(questions, user_answers)
        st.session_state["latest_quiz_result"] = result

        threshold = float(st.session_state.get("mastery_threshold", 70.0))
        mastery_map = dict(st.session_state.get("mastery_map", {}))
        recovered_set = set(st.session_state.get("recovered_concepts", set()))
        for cname, cscore in result["concept_scores"].items():
            mastery_map[cname] = cscore
            if cscore < threshold and cname in recovered_set:
                recovered_set.remove(cname)
        st.session_state["mastery_map"] = mastery_map
        st.session_state["recovered_concepts"] = recovered_set

        history = list(st.session_state.get("quiz_history", []))
        history.append(
            {
                "attempt": len(history) + 1,
                "timestamp": datetime.now().strftime("%H:%M:%S"),
                "accuracy": result["accuracy"],
                "correct": result["correct"],
                "total": result["total"],
            }
        )
        st.session_state["quiz_history"] = history

        user = st.session_state.get("auth_user")
        if user and user.get("id"):
            log_user_activity(
                user["id"],
                "Completed Diagnostic Quiz",
                f"Scored {result['correct']}/{result['total']} ({result['accuracy']:.0f}%) on {doc.filename}",
            )

    latest = st.session_state.get("latest_quiz_result")
    if latest:
        st.subheader(f"Score: {latest['correct']}/{latest['total']} ({latest['accuracy']:.0f}%)")
        for item in latest["details"]:
            if item["is_correct"]:
                st.success(
                    f"Q{item['qid']} ({item['concept']} · Page {item['source_page']}): "
                    f"Correct! — \"{item['explanation']}\""
                )
            else:
                st.error(
                    f"Q{item['qid']} ({item['concept']} · Page {item['source_page']}): "
                    f"Selected '{item['selected']}', correct answer is '{item['correct_answer']}'. "
                    f"Source: \"{item['explanation']}\""
                )

        b1, b2, _ = st.columns([1.3, 1.3, 2.4])
        with b1:
            if st.button("Open Learning Recovery Plan →", type="primary", width="stretch"):
                navigate_to("Learning Recovery Plan")
        with b2:
            if st.button("View Learning Progress →", type="secondary", width="stretch"):
                navigate_to("Learning Progress")


def render_learning_recovery_page(navigate_to: Callable[[str], None]) -> None:
    """Render prerequisite-ordered Learning Recovery Plan."""
    st.markdown(
        '<div class="cb-section-label">Targeted Gap Recovery</div>'
        '<div class="cb-section-heading">Learning Recovery Plan</div>',
        unsafe_allow_html=True,
    )

    doc = st.session_state.get("document")
    concepts = st.session_state.get("concepts", [])
    graph = st.session_state.get("concept_graph")
    mastery_map = st.session_state.get("mastery_map", {})
    recovered_set: set[str] = st.session_state.get("recovered_concepts", set())
    threshold = float(st.session_state.get("mastery_threshold", 70.0))

    if doc is None or not concepts:
        st.warning("Upload and analyze a PDF first to unlock your Learning Recovery Plan.")
        if st.button("Go to Upload Study Material →", type="primary"):
            navigate_to("Upload Study Material")
        return

    if not mastery_map:
        st.info("Take the Diagnostic Quiz first so we can detect your gaps and order prerequisites.")
        if st.button("Take Diagnostic Quiz →", type="primary"):
            navigate_to("Diagnostic Quiz")
        return

    plan = build_recovery_plan(concepts, graph, mastery_map, recovered_set, threshold=threshold)

    if not plan:
        st.success(f"Every tested concept now meets your {threshold:.0f}% target (or has been recovered)!")
        if recovered_set:
            st.write("Improved concepts:", ", ".join(sorted(recovered_set)))
        if st.button("Retake Diagnostic Quiz", type="secondary"):
            navigate_to("Diagnostic Quiz")
        return

    st.write(f"Follow these **{len(plan)}** ordered step(s)—starting with foundational prerequisites.")

    for step in plan:
        with st.container(border=True):
            top_l, top_r = st.columns([3, 1])
            with top_l:
                st.markdown(f"### Step {step.order}: {step.concept_name}")
                st.caption(step.reason)
            with top_r:
                score_label = (
                    f"{step.current_mastery:.0f}% mastery"
                    if step.current_mastery is not None
                    else "Prerequisite"
                )
                st.markdown(f"**Status:** `{score_label}`")

            if step.prerequisites:
                st.markdown(f"**Prerequisites:** {', '.join(step.prerequisites)}")

            st.markdown(f"**Study Excerpt (Page {step.source_page}):** {step.study_excerpt}")

            sb1, sb2 = st.columns(2)
            with sb1:
                if st.button(f"Open Page {step.source_page} in Study Reader", key=f"rec_read_{step.concept_name}", width="stretch"):
                    st.session_state["reader_page"] = step.source_page
                    navigate_to("Study Reader")
            with sb2:
                if st.button(f"Mark '{step.concept_name}' as Improved ✓", key=f"recover_btn_{step.concept_name}", type="primary", width="stretch"):
                    updated = set(st.session_state.get("recovered_concepts", set()))
                    updated.add(step.concept_name)
                    st.session_state["recovered_concepts"] = updated
                    user = st.session_state.get("auth_user")
                    if user and user.get("id"):
                        log_user_activity(user["id"], "Concept Improved", f"Completed recovery for {step.concept_name}")
                    st.toast(f"Marked '{step.concept_name}' as improved!")
                    st.rerun()

    st.divider()
    st.subheader("Targeted Recovery Recheck")
    weak_names = [s.concept_name for s in plan]
    recheck_qs = generate_diagnostic_quiz(
        concepts,
        num_questions=min(4, len(weak_names)),
        seed=st.session_state.get("quiz_seed", 42) + 99,
        focus_concepts=weak_names,
    )
    if recheck_qs:
        with st.form("recovery_recheck_form"):
            recheck_answers: Dict[int, str] = {}
            for q in recheck_qs:
                st.markdown(f"**Recheck {q.qid}** *(Page {q.source_page})*: {q.prompt}")
                ans = st.radio(
                    f"Answer for Recheck {q.qid}",
                    options=q.options,
                    index=None,
                    key=f"recheck_q_{q.qid}_{len(recovered_set)}",
                )
                if ans is not None:
                    recheck_answers[q.qid] = ans
            recheck_submit = st.form_submit_button("Verify Recovery Answers", type="primary")

        if recheck_submit:
            res = grade_quiz(recheck_qs, recheck_answers)
            updated_mastery = dict(st.session_state.get("mastery_map", {}))
            updated_recovered = set(st.session_state.get("recovered_concepts", set()))
            for cname, cscore in res["concept_scores"].items():
                updated_mastery[cname] = cscore
                if cscore >= threshold:
                    updated_recovered.add(cname)
            st.session_state["mastery_map"] = updated_mastery
            st.session_state["recovered_concepts"] = updated_recovered
            user = st.session_state.get("auth_user")
            if user and user.get("id"):
                log_user_activity(user["id"], "Recovery Recheck", f"Scored {res['correct']}/{res['total']} ({res['accuracy']:.0f}%)")
            st.success(f"Recheck score: {res['correct']}/{res['total']} ({res['accuracy']:.0f}%). Mastery updated!")


def render_learning_progress_page(navigate_to: Callable[[str], None]) -> None:
    """Render Step 8: Personal Learning Progress & History using actual data."""
    st.markdown(
        '<div class="cb-section-label">Personal Learning Telemetry</div>'
        '<div class="cb-section-heading">Learning Progress &amp; History</div>',
        unsafe_allow_html=True,
    )

    user = st.session_state.get("auth_user") or {}
    doc = st.session_state.get("document")
    concepts = st.session_state.get("concepts", [])
    mastery_map: Dict[str, float] = st.session_state.get("mastery_map", {})
    quiz_history: List[dict] = st.session_state.get("quiz_history", [])
    recovered_set: set[str] = st.session_state.get("recovered_concepts", set())
    threshold = float(st.session_state.get("mastery_threshold", 70.0))

    encouragement = _friendly_progress_message(doc, mastery_map, recovered_set, threshold)
    st.markdown(
        f"""
<div class="cb-card" style="border-left:4px solid #78958A; margin-bottom:1rem;">
    <div style="font-size:0.78rem; font-weight:700; color:#78958A; text-transform:uppercase; letter-spacing:0.06em;">
        Personal Coach Note for {html.escape(user.get('full_name', 'Learner'))}
    </div>
    <div style="font-size:1.05rem; font-weight:600; color:#142C3A; margin-top:0.2rem;">
        {html.escape(encouragement)}
    </div>
</div>
        """,
        unsafe_allow_html=True,
    )

    gaps = [c for c, v in mastery_map.items() if v < threshold and c not in recovered_set]
    improved = sorted(set(recovered_set) | {c for c, v in mastery_map.items() if v >= threshold})
    docs_count = int(user.get("docs_analyzed", 1 if doc else 0))
    if doc and docs_count == 0:
        docs_count = 1

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_metric_card("Uploaded Documents", str(docs_count), doc.filename if doc else "None active", "#D5A66B")
    with k2:
        render_metric_card("Completed Quizzes", str(len(quiz_history)), "Real graded attempts", "#142C3A")
    with k3:
        render_metric_card("Knowledge Gaps", str(len(gaps)), ", ".join(gaps[:2]) if gaps else "None active", "#D5A66B")
    with k4:
        render_metric_card("Improved Concepts", str(len(improved)), ", ".join(improved[:2]) if improved else "Keep practicing", "#78958A")

    col_left, col_right = st.columns(2, gap="large")
    with col_left:
        if mastery_map:
            m_df = pd.DataFrame(
                [
                    {
                        "Concept": k,
                        "Mastery (%)": 100.0 if (k in recovered_set and v < threshold) else v,
                        "Status": "Improved / Mastered"
                        if (v >= threshold or k in recovered_set)
                        else "Knowledge Gap",
                    }
                    for k, v in mastery_map.items()
                ]
            )
            fig_bar = px.bar(
                m_df,
                x="Concept",
                y="Mastery (%)",
                color="Status",
                color_discrete_map={
                    "Improved / Mastered": PALETTE["sage_green"],
                    "Knowledge Gap": PALETTE["warm_sand"],
                },
                title="Concept Mastery & Gaps",
            )
            fig_bar.update_layout(yaxis_range=[0, 108])
            _apply_plotly_theme(fig_bar, height=320)
            st.plotly_chart(fig_bar, width="stretch")
        else:
            st.info("Complete a Diagnostic Quiz to display your per-concept mastery chart.")

    with col_right:
        if quiz_history:
            h_df = pd.DataFrame(quiz_history)
            fig_line = px.line(
                h_df,
                x="attempt",
                y="accuracy",
                markers=True,
                title="Quiz Accuracy Across Attempts",
                labels={"attempt": "Attempt #", "accuracy": "Accuracy (%)"},
            )
            fig_line.update_traces(
                line=dict(color=PALETTE["midnight_teal"], width=3),
                marker=dict(size=9, color=PALETTE["warm_sand"]),
            )
            fig_line.update_layout(yaxis_range=[0, 108])
            _apply_plotly_theme(fig_line, height=320)
            st.plotly_chart(fig_line, width="stretch")
        else:
            st.info("Your quiz score progression chart will appear after your first completed quiz.")

    # Learning History + Recommended Next Steps
    h_col, n_col = st.columns(2, gap="large")
    with h_col:
        st.subheader("Learning History")
        activities = get_user_activity(user["id"], limit=8) if user.get("id") else []
        if activities:
            for act in activities:
                ts = act["created_at"][:16].replace("T", " ")
                st.markdown(f"- **{act['action']}** ({ts}): {act['detail']}")
        else:
            st.write("No recorded learning history yet.")

    with n_col:
        st.subheader("Recommended Next Steps")
        for idx, rec in enumerate(_compute_recommended_steps(doc, concepts, mastery_map, recovered_set, threshold)):
            st.markdown(f"**{idx + 1}. {rec['title']}** — {rec['desc']}")
            if st.button(rec["btn"], key=f"prog_next_{idx}"):
                navigate_to(rec["page"])


def render_settings_page(navigate_to: Callable[[str], None]) -> None:
    """Render language, mastery threshold, and security settings."""
    st.markdown(
        '<div class="cb-section-label">Preferences</div>'
        '<div class="cb-section-heading">Settings</div>',
        unsafe_allow_html=True,
    )

    user = st.session_state.get("auth_user") or {}
    current_lang = user.get("preferred_language", "English")
    lang_index = list(SUPPORTED_LANGUAGES).index(current_lang) if current_lang in SUPPORTED_LANGUAGES else 0

    with st.container(border=True):
        selected_lang = st.selectbox("Preferred Explanation Language", list(SUPPORTED_LANGUAGES), index=lang_index)
        threshold = st.slider(
            "Knowledge-Gap Mastery Threshold (%)",
            min_value=50,
            max_value=90,
            value=int(st.session_state.get("mastery_threshold", 70)),
            step=5,
        )
        max_concepts = st.slider(
            "Maximum Concepts Extracted per PDF",
            min_value=6,
            max_value=18,
            value=int(st.session_state.get("max_concepts", 12)),
            step=1,
        )
        if st.button("Save Settings", type="primary"):
            st.session_state["mastery_threshold"] = float(threshold)
            st.session_state["max_concepts"] = int(max_concepts)
            st.session_state["reader_language"] = selected_lang
            if user.get("id"):
                ok, _, updated_user = update_user_profile(
                    user_id=user["id"],
                    full_name=user.get("full_name", "Learner"),
                    preferred_language=selected_lang,
                )
                if ok and updated_user:
                    st.session_state["auth_user"] = updated_user
            st.success("Preferences updated!")


def render_user_profile_page(navigate_to: Callable[[str], None]) -> None:
    """Render Student Profile, Progress Summary, and Password Management."""
    st.markdown(
        '<div class="cb-section-label">Student Profile</div>'
        '<div class="cb-section-heading">Your Profile &amp; Learning Summary</div>',
        unsafe_allow_html=True,
    )

    user = st.session_state.get("auth_user") or {}
    if not user:
        st.warning("No active user found.")
        return

    doc = st.session_state.get("document")
    mastery_map = st.session_state.get("mastery_map", {})
    recovered_set = st.session_state.get("recovered_concepts", set())
    quiz_history = st.session_state.get("quiz_history", [])
    threshold = float(st.session_state.get("mastery_threshold", 70.0))

    st.markdown(
        f"""
<div class="cb-hero-card" style="padding:1.5rem 1.75rem;">
    <div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:1rem;">
        <div>
            <div style="font-family:'Newsreader',Georgia,serif; font-size:1.75rem; font-weight:700; color:#FFFFFF;">
                {html.escape(user.get('full_name', 'Learner'))}
            </div>
            <div style="font-size:0.9rem; color:#E8E4D9;">{html.escape(user.get('email', ''))}</div>
        </div>
        <div style="display:flex; gap:0.5rem; flex-wrap:wrap;">
            <span class="cb-pill cb-pill-sand-dark">Language: {html.escape(user.get('preferred_language', 'English'))}</span>
            <span class="cb-pill cb-pill-sand-dark">Docs Analyzed: {int(user.get('docs_analyzed', 0))}</span>
            <span class="cb-pill cb-pill-sand-dark">Quizzes Completed: {len(quiz_history)}</span>
        </div>
    </div>
    <p style="margin:0.8rem 0 0 0; color:#D5A66B; font-size:0.95rem;">
        {html.escape(_friendly_progress_message(doc, mastery_map, recovered_set, threshold))}
    </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    col_p1, col_p2 = st.columns(2, gap="large")
    with col_p1:
        with st.container(border=True):
            st.subheader("Edit Student Details")
            new_name = st.text_input("Full Name", value=user.get("full_name", ""))
            lang_idx = (
                list(SUPPORTED_LANGUAGES).index(user.get("preferred_language", "English"))
                if user.get("preferred_language") in SUPPORTED_LANGUAGES
                else 0
            )
            new_lang = st.selectbox("Preferred Language", list(SUPPORTED_LANGUAGES), index=lang_idx)
            if st.button("Save Profile", type="primary", width="stretch"):
                ok, msg, updated = update_user_profile(user["id"], new_name, new_lang)
                if ok and updated:
                    st.session_state["auth_user"] = updated
                    st.session_state["reader_language"] = new_lang
                    st.success(msg)
                else:
                    st.error(msg)

    with col_p2:
        with st.container(border=True):
            st.subheader("Change Password")
            show_sec_pw = st.checkbox("Show passwords", key="profile_show_pw")
            mode = "default" if show_sec_pw else "password"
            curr_pw = st.text_input("Current Password", type=mode, key="prof_curr_pw")
            new_pw = st.text_input("New Password", type=mode, key="prof_new_pw")
            conf_pw = st.text_input("Confirm New Password", type=mode, key="prof_conf_pw")
            if st.button("Update Password", type="secondary", width="stretch"):
                ok, msg = change_user_password(user["id"], curr_pw, new_pw, conf_pw)
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
