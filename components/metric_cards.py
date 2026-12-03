"""Reusable KPI rows, empty-state helpers, and navigation action cards."""

from __future__ import annotations

from typing import Optional

import streamlit as st


def render_kpi_row(metrics: list[tuple[str, str | int, Optional[str]]]) -> None:
    """Render a responsive row of KPI metric cards without horizontal overflow."""
    if not metrics:
        return
    cols = st.columns(len(metrics))
    for col, (label, value, delta) in zip(cols, metrics):
        with col:
            if delta is not None:
                st.metric(label, value, delta=delta)
            else:
                st.metric(label, value)


def navigate_to_page(page_key: str, fallback_label: str) -> None:
    """Navigate cleanly to a registered st.Page or show a helpful navigation hint."""
    nav_pages = st.session_state.get("nav_pages")
    if isinstance(nav_pages, dict) and page_key in nav_pages:
        st.switch_page(nav_pages[page_key])
    else:
        st.info(f"Open **{fallback_label}** from the left sidebar navigation.")


def render_action_card(
    title: str,
    description: str,
    button_label: str,
    page_key: str,
    fallback_label: str,
    *,
    key: str,
) -> None:
    """Render an actionable overview card linking to a core workflow page."""
    with st.container(border=True):
        st.markdown(f"**{title}**")
        st.caption(description)
        if st.button(button_label, key=key, width="stretch"):
            navigate_to_page(page_key, fallback_label)
