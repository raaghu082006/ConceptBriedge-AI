"""Streamlit page for Gemini-powered adaptive concept explanations."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import apply_app_styles
from components.sidebar import render_student_sidebar
from config.settings import get_settings
from database.db import DatabaseError, ensure_database_initialized
from database.operations import get_student_concepts
from modules.adaptive_explainer import (
    EXPLANATION_STYLES,
    AdaptiveExplanationError,
    generate_adaptive_explanation,
)
from modules.ai_engine import (
    AIAuthenticationError,
    AIConfigurationError,
    AIEngineError,
    AIModelError,
    AINetworkError,
    AIRateLimitError,
)
from modules.knowledge_gap_detector import detect_student_knowledge_gaps
from utils.logger import log_event, log_unexpected_exception, redact_sensitive_data
from utils.session import init_common_session_state


def render_adaptive_explanation_page() -> None:
    """Render the Adaptive Explanation page requiring explicit user trigger."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()
    settings = get_settings()

    st.title("Adaptive Explanation")
    st.caption(
        "ConceptBridge AI — Request personalized, source-grounded explanations tailored "
        "to your preferred learning style and difficulty."
    )

    if settings.is_llm_configured:
        st.caption(f"AI Engine: **Gemini** (`{settings.llm_model}`) — API key configured")
    else:
        st.warning(
            "Gemini API credentials are not configured in `.env`. "
            "Configure `LLM_API_KEY` before generating adaptive explanations."
        )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to explore concepts.")
        return

    concepts = get_student_concepts(student_id)
    if not concepts:
        st.info(
            "No extracted concepts found for this student. "
            "Upload a PDF and extract concepts in **Concept Analysis** first."
        )
        return

    gaps = detect_student_knowledge_gaps(student_id)
    gap_by_cid = {g.concept_id: g for g in gaps}
    concept_map = {c["id"]: c for c in concepts}

    def _format_concept(cid: int) -> str:
        c = concept_map[cid]
        g = gap_by_cid.get(cid)
        if g:
            return f"{c['concept_name']} [{g.status} — {g.accuracy:.0f}%]"
        return f"{c['concept_name']} ({c.get('difficulty_label', 'Intermediate')})"

    c1, c2, c3 = st.columns([2, 2, 1])
    with c1:
        selected_cid = st.selectbox(
            "Select Concept",
            options=list(concept_map.keys()),
            format_func=_format_concept,
            key="adaptive_exp_concept",
        )
    with c2:
        selected_style = st.selectbox(
            "Explanation Style",
            options=list(EXPLANATION_STYLES),
            key="adaptive_exp_style",
        )
    with c3:
        selected_diff = st.selectbox(
            "Difficulty Level",
            options=["Auto", "Beginner", "Intermediate", "Advanced"],
            key="adaptive_exp_diff",
        )

    selected_concept = concept_map[selected_cid]
    with st.expander("Stored Concept Reference & Source Pages", expanded=False):
        st.markdown(f"**Definition:** {selected_concept.get('definition') or 'N/A'}")
        pages = selected_concept.get("source_pages") or []
        st.markdown(
            "**Source Pages:** " + (", ".join(f"Page {p}" for p in pages) if pages else "N/A")
        )
        for ev in selected_concept.get("source_evidence") or []:
            st.info(f'"{ev}"')

    cache_key = f"{student_id}:{selected_cid}:{selected_style}:{selected_diff}"
    if st.button("Generate Explanation", type="primary", key="generate_explanation_btn"):
        try:
            with st.spinner(f"Generating '{selected_style}' explanation with Gemini..."):
                res = generate_adaptive_explanation(
                    selected_cid,
                    selected_style,  # type: ignore[arg-type]
                    target_difficulty=None if selected_diff == "Auto" else selected_diff,  # type: ignore[arg-type]
                )
            st.session_state.adaptive_explanations_cache[cache_key] = res.model_dump()
            log_event(
                f"Generated adaptive explanation for concept_id={selected_cid}, style='{selected_style}'.",
                logger_name="ui",
            )
        except (
            AIConfigurationError,
            AIAuthenticationError,
            AIRateLimitError,
            AINetworkError,
            AIModelError,
            AIEngineError,
            AdaptiveExplanationError,
            DatabaseError,
        ) as exc:
            st.error(f"Could not generate explanation: {redact_sensitive_data(str(exc))}")
        except Exception as exc:
            log_unexpected_exception("adaptive_explanation_page", exc)
            st.error(f"Unexpected error: {redact_sensitive_data(str(exc))}")

    cached = st.session_state.get("adaptive_explanations_cache", {}).get(cache_key)
    if not cached:
        st.info(
            "Choose a concept and explanation style above, then click **Generate Explanation**."
        )
        return

    content = cached["content"]
    st.markdown("---")
    st.subheader(f"{cached['concept_name']} — {cached['style']}")
    st.caption(
        f"Tailored Difficulty: **{cached['target_difficulty']}** | "
        f"Model: `{cached['model_used']}`"
    )

    for w in cached.get("warnings") or []:
        st.warning(w)

    with st.container(border=True):
        st.markdown(f"**Summary:** {content['summary']}")
        st.markdown(content["explanation"])

        if content.get("step_by_step_points"):
            st.markdown("#### Step-by-Step Breakdown")
            for idx, step in enumerate(content["step_by_step_points"], start=1):
                st.markdown(f"{idx}. {step}")

        if content.get("example_or_analogy"):
            st.markdown("#### Example / Analogy")
            st.success(content["example_or_analogy"])

        if content.get("key_takeaways"):
            st.markdown("#### Key Takeaways")
            for tk in content["key_takeaways"]:
                st.markdown(f"- {tk}")

    with st.expander("Supporting Source References", expanded=True):
        pages = content.get("source_pages") or []
        st.markdown(
            "**Source Pages:** " + (", ".join(f"Page {p}" for p in pages) if pages else "N/A")
        )
        for ev in content.get("grounded_evidence") or []:
            st.info(f'"{ev}"')


if __name__ == "__main__":
    st.set_page_config(
        page_title="Adaptive Explanation | ConceptBridge AI",
        page_icon="💡",
        layout="wide",
    )
    render_adaptive_explanation_page()
