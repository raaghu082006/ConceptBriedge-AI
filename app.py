"""ConceptBridge AI — Human-Centred Educational Platform with 3D Transitions."""

from __future__ import annotations

import html

import streamlit as st

from src.animations import (
    render_login_success_animation,
    render_logout_animation,
    render_opening_animation,
)
from src.auth import init_auth_db, revoke_remember_token, verify_remember_token
from src.auth_views import render_auth_page
from src.styles import brand_logo_svg, inject_custom_css
from src.views import (
    render_concept_analysis_page,
    render_dashboard_page,
    render_diagnostic_quiz_page,
    render_learning_progress_page,
    render_learning_recovery_page,
    render_settings_page,
    render_study_reader_page,
    render_upload_materials_page,
    render_user_profile_page,
)

NAV_PAGES = [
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
]


def _init_session_state() -> None:
    defaults = {
        "opening_seen": False,
        "auth_transition": None,
        "auth_user": None,
        "auth_mode": "login",
        "show_forgot_password": False,
        "remember_token": None,
        "pdf_bytes": None,
        "document": None,
        "concepts": [],
        "concept_graph": None,
        "processed_file_sig": None,
        "reader_page": 1,
        "reader_zoom": 1.3,
        "visited_pages": set(),
        "dismissed_suggestions": set(),
        "reader_focus_section": "simplify",
        "quiz_questions": [],
        "quiz_num_q": None,
        "latest_quiz_result": None,
        "quiz_history": [],
        "mastery_map": {},
        "recovered_concepts": set(),
        "quiz_seed": 42,
        "mastery_threshold": 70.0,
        "max_concepts": 12,
        "nav_radio": "Dashboard",
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def navigate_to(page_name: str) -> None:
    """Safely switch active sidebar page on the next rerun."""
    if page_name in NAV_PAGES:
        st.session_state["pending_nav"] = page_name
        st.rerun()


def perform_logout() -> None:
    """Securely end session, clear all protected content, and show 3D thank-you."""
    token = st.session_state.get("remember_token") or st.query_params.get("auth_token")
    if token:
        revoke_remember_token(str(token))
    if "auth_token" in st.query_params:
        del st.query_params["auth_token"]

    for key in (
        "auth_user",
        "remember_token",
        "pdf_bytes",
        "document",
        "concepts",
        "concept_graph",
        "processed_file_sig",
        "quiz_questions",
        "quiz_num_q",
        "latest_quiz_result",
        "quiz_history",
        "mastery_map",
        "recovered_concepts",
        "visited_pages",
        "dismissed_suggestions",
    ):
        if key in ("concepts", "quiz_questions", "quiz_history"):
            st.session_state[key] = []
        elif key == "mastery_map":
            st.session_state[key] = {}
        elif key in ("recovered_concepts", "visited_pages", "dismissed_suggestions"):
            st.session_state[key] = set()
        else:
            st.session_state[key] = None

    st.session_state["reader_page"] = 1
    st.session_state["auth_mode"] = "login"
    st.session_state["show_forgot_password"] = False
    st.session_state["auth_transition"] = "logout_bye"
    st.session_state["pending_nav"] = "Dashboard"
    st.rerun()


def render_logout_confirmation() -> None:
    """Ask for logout confirmation before ending the authenticated session."""
    st.markdown(
        '<div class="cb-section-label">Session Security</div>'
        '<div class="cb-section-heading">Sign Out of ConceptBridge AI</div>',
        unsafe_allow_html=True,
    )
    with st.container(border=True):
        st.markdown("#### Are you sure you want to log out?")
        st.write(
            "Signing out clears your active session data from memory and returns you to the login screen."
        )
        c1, c2, _ = st.columns([1.2, 1.4, 2.0])
        with c1:
            if st.button("Yes, Sign Out →", type="primary", width="stretch"):
                perform_logout()
        with c2:
            if st.button("Stay Signed In", type="secondary", width="stretch"):
                navigate_to("Dashboard")


def render_sidebar() -> str:
    """Render the Midnight Teal sidebar with ConceptBridge AI logo and navigation."""
    user = st.session_state.get("auth_user") or {}
    with st.sidebar:
        st.markdown(
            f"""
<div class="cb-brand-box">
    {brand_logo_svg(38, dark_bg=True)}
    <div>
        <div style="font-family:'Newsreader',Georgia,serif; font-size:1.15rem; font-weight:700; color:#FFFFFF; line-height:1.15;">
            ConceptBridge AI
        </div>
        <div style="font-size:0.73rem; color:#D5A66B; font-weight:600;">
            Every Concept Has a Connection
        </div>
    </div>
</div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown(
            '<div style="font-size:0.72rem; text-transform:uppercase; letter-spacing:0.09em; color:#D5A66B; font-weight:700; margin-bottom:0.35rem;">'
            'Learning Studio'
            '</div>',
            unsafe_allow_html=True,
        )

        selected_page = st.radio(
            "Navigation",
            options=NAV_PAGES,
            key="nav_radio",
            label_visibility="collapsed",
        )

        doc = st.session_state.get("document")
        concepts = st.session_state.get("concepts", [])
        mastery_map = st.session_state.get("mastery_map", {})

        doc_status = doc.filename if doc else "No PDF loaded"
        if len(doc_status) > 22:
            doc_status = doc_status[:19] + "..."
        safe_doc = html.escape(doc_status)
        safe_user = html.escape(user.get("full_name", "Learner"))
        avg_str = (
            f"{sum(mastery_map.values()) / len(mastery_map):.0f}%"
            if mastery_map
            else "Untested"
        )

        st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)
        st.markdown(
            f"""
<div style="background:rgba(255,255,255,0.06); border:1px solid rgba(213,166,107,0.3); border-radius:12px; padding:0.85rem 0.95rem;">
    <div style="font-size:0.7rem; text-transform:uppercase; letter-spacing:0.08em; color:#D5A66B; font-weight:700;">
        Active Learner
    </div>
    <div style="font-size:0.9rem; color:#FFFFFF; font-weight:700; margin:0.2rem 0 0.3rem 0;">
        {safe_user}
    </div>
    <div style="font-size:0.77rem; color:#E8E4D9; line-height:1.5;">
        📄 {safe_doc}<br/>
        Concepts: <strong style="color:#D5A66B;">{len(concepts)}</strong> ·
        Mastery: <strong style="color:#78958A;">{avg_str}</strong>
    </div>
</div>
            """,
            unsafe_allow_html=True,
        )

    return selected_page


def main() -> None:
    st.set_page_config(
        page_title="ConceptBridge AI | Every Concept Has a Connection",
        page_icon="📘",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    init_auth_db()
    _init_session_state()

    # Restore remembered session if valid token exists
    if st.session_state.get("auth_user") is None and st.session_state.get("auth_transition") != "logout_bye":
        token = st.query_params.get("auth_token")
        if token:
            remembered_user = verify_remember_token(str(token))
            if remembered_user is not None:
                st.session_state["auth_user"] = remembered_user
                st.session_state["remember_token"] = str(token)
                st.session_state["opening_seen"] = True

    if "pending_nav" in st.session_state:
        target = st.session_state.pop("pending_nav")
        if target in NAV_PAGES:
            st.session_state["nav_radio"] = target

    # Step 2: 3D Opening Welcome Animation (runs once per new session)
    if not st.session_state.get("opening_seen", False):
        inject_custom_css(hide_sidebar=True, dark_stage=True)
        if render_opening_animation():
            st.session_state["opening_seen"] = True
            st.rerun()
        return

    # Step 4: 3D Logout Thank-You Animation (after session has been cleared)
    if st.session_state.get("auth_transition") == "logout_bye":
        inject_custom_css(hide_sidebar=True, dark_stage=True)
        if render_logout_animation():
            st.session_state["auth_transition"] = None
            st.rerun()
        return

    # Unauthenticated gate -> Login / Registration page
    user = st.session_state.get("auth_user")
    if user is None:
        inject_custom_css(hide_sidebar=True, dark_stage=False)
        render_auth_page()
        return

    # Step 3: Login Success Animation (only after valid authentication)
    if st.session_state.get("auth_transition") == "login_success":
        inject_custom_css(hide_sidebar=True, dark_stage=True)
        if render_login_success_animation(user.get("full_name", "")):
            st.session_state["auth_transition"] = None
            st.rerun()
        return

    # Authenticated Workspace
    inject_custom_css(hide_sidebar=False, dark_stage=False)
    active_page = render_sidebar()

    if active_page == "Logout":
        render_logout_confirmation()
        return

    page_handlers = {
        "Dashboard": render_dashboard_page,
        "Upload Study Material": render_upload_materials_page,
        "Study Reader": render_study_reader_page,
        "Concept Analysis": render_concept_analysis_page,
        "Diagnostic Quiz": render_diagnostic_quiz_page,
        "Learning Recovery Plan": render_learning_recovery_page,
        "Learning Progress": render_learning_progress_page,
        "Settings": render_settings_page,
        "User Profile": render_user_profile_page,
    }

    handler = page_handlers.get(active_page, render_dashboard_page)
    handler(navigate_to)


if __name__ == "__main__":
    main()
