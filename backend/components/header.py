"""Shared styling, page headers, and accessible status badges for ConceptBridge AI."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from config.settings import get_settings

_APP_CSS = """
<style>
.block-container {
    padding-top: 1.5rem;
    padding-bottom: 2.5rem;
    max-width: 1220px;
}
h1, h2, h3 {
    letter-spacing: -0.01em;
}
div[data-testid="stMetric"] {
    background-color: rgba(128, 128, 128, 0.06);
    border: 1px solid rgba(128, 128, 128, 0.18);
    border-radius: 10px;
    padding: 0.75rem 0.9rem;
}
div[data-testid="stMetricValue"] {
    font-size: 1.55rem;
}
.cb-status-pill {
    display: inline-block;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    border: 1px solid rgba(128, 128, 128, 0.35);
    margin-bottom: 0.35rem;
}
</style>
"""


def apply_app_styles() -> None:
    """Apply consistent layout spacing, typography, and accessible card styling."""
    st.markdown(_APP_CSS, unsafe_allow_html=True)


def render_page_header(
    title: str,
    subtitle: str,
    *,
    show_ai_status: bool = False,
    ai_offline_message: Optional[str] = None,
) -> None:
    """Render a consistent page title, caption, and optional safe Gemini status indicator."""
    apply_app_styles()
    st.title(title)
    st.caption(f"ConceptBridge AI — {subtitle}")
    if show_ai_status:
        settings = get_settings()
        if settings.is_llm_configured:
            st.caption(
                f"PDF Extraction: **Local Active** · AI Tutor/Quiz: **Gemini** (`{settings.llm_model}`)"
            )
        else:
            msg = ai_offline_message or (
                "Local PDF extraction is active, while Gemini tutor/quiz features require `LLM_API_KEY` in `.env`."
            )
            st.warning(f"[AI TUTOR OFFLINE] {msg}")


def format_status_label(status: str) -> str:
    """Provide accessible text-plus-icon labels so status never relies on color alone."""
    normalized = (status or "").strip()
    mapping = {
        "Strong": "[STRONG] Strong",
        "Improving": "[IMPROVING] Improving",
        "Needs Revision": "[REVISION] Needs Revision",
        "Critical Gap": "[CRITICAL] Critical Gap",
        "Not Assessed": "[NEW] Not Assessed",
        "completed": "[DONE] Completed",
        "pending": "[PENDING] Pending",
        "in_progress": "[ACTIVE] In Progress",
        "skipped": "[SKIPPED] Skipped",
    }
    return mapping.get(normalized, normalized)
