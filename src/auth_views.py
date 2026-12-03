"""Editorial Login, Registration, and Password Reset views for ConceptBridge AI."""

from __future__ import annotations

import streamlit as st

from src.animations import render_auth_3d_showcase
from src.auth import (
    SUPPORTED_LANGUAGES,
    authenticate_user,
    complete_password_reset,
    create_remember_token,
    register_user,
    request_password_reset,
)


def _complete_login(user: dict, remember_me: bool) -> None:
    """Persist authenticated user and trigger the post-login 3D welcome animation."""
    st.session_state["auth_user"] = user
    st.session_state["auth_transition"] = "login_success"
    st.session_state["mastery_threshold"] = st.session_state.get("mastery_threshold", 70.0)
    st.session_state["max_concepts"] = st.session_state.get("max_concepts", 12)
    st.session_state["pending_nav"] = "Dashboard"

    if remember_me:
        token = create_remember_token(user["id"])
        st.session_state["remember_token"] = token
        st.query_params["auth_token"] = token
    else:
        st.session_state.pop("remember_token", None)
        if "auth_token" in st.query_params:
            del st.query_params["auth_token"]

    st.rerun()


def _render_login_card() -> None:
    """Render the right-side editorial Login & Forgot Password card."""
    st.markdown(
        """
<div class="cb-auth-card-head">
    <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.4rem;">
        <span class="cb-pill cb-pill-sage">Learner Sign In</span>
        <span style="font-size:0.75rem; color:#78958A; font-weight:600;">PBKDF2-SHA256 Protected</span>
    </div>
    <h2 style="font-family:'Newsreader',Georgia,serif; font-size:1.85rem; font-weight:700; color:#142C3A; margin:0 0 0.2rem 0;">
        Welcome Back
    </h2>
    <p style="font-size:0.92rem; color:#252B2A; opacity:0.8; margin:0;">
        Continue your personalized learning journey.
    </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        if st.session_state.get("show_forgot_password", False):
            st.markdown("#### Reset Your Password")
            st.caption(
                "Enter your registered email to generate a 6-digit verification code. "
                "In offline local mode, the verification code is displayed below."
            )
            reset_email = st.text_input(
                "Registered Email Address",
                placeholder="you@example.com",
                key="reset_email_input",
            )
            if st.button("Send Verification Code", type="secondary", width="stretch"):
                ok, msg, code = request_password_reset(reset_email)
                if ok and code:
                    st.session_state["local_reset_hint"] = code
                    st.success(f"{msg} Local verification code: `{code}`")
                else:
                    st.error(msg)

            if st.session_state.get("local_reset_hint"):
                st.info(
                    f"Active local reset code: `{st.session_state['local_reset_hint']}` "
                    "(expires in 10 minutes)"
                )

            reset_code = st.text_input(
                "6-Digit Verification Code",
                placeholder="Enter 6-digit code",
                key="reset_code_input",
            )
            show_reset_pw = st.checkbox("Show new password", key="show_reset_pw")
            pw_type = "default" if show_reset_pw else "password"
            new_pw = st.text_input(
                "New Password",
                type=pw_type,
                placeholder="At least 8 chars with letter & number",
                key="reset_new_pw",
            )
            confirm_new_pw = st.text_input(
                "Confirm New Password",
                type=pw_type,
                placeholder="Re-enter new password",
                key="reset_confirm_pw",
            )

            col_r1, col_r2 = st.columns(2)
            with col_r1:
                if st.button("Update Password", type="primary", width="stretch"):
                    ok, msg = complete_password_reset(
                        reset_email, reset_code, new_pw, confirm_new_pw
                    )
                    if ok:
                        st.session_state["show_forgot_password"] = False
                        st.session_state.pop("local_reset_hint", None)
                        st.session_state["auth_flash"] = msg
                        st.rerun()
                    else:
                        st.error(msg)
            with col_r2:
                if st.button("Back to Sign In", type="secondary", width="stretch"):
                    st.session_state["show_forgot_password"] = False
                    st.session_state.pop("local_reset_hint", None)
                    st.rerun()
            return

        if st.session_state.get("auth_flash"):
            st.success(st.session_state.pop("auth_flash"))

        email = st.text_input(
            "Email Address",
            placeholder="alex@university.edu",
            key="login_email",
        )
        show_password = st.checkbox("Show Password", key="login_show_pw")
        password = st.text_input(
            "Password",
            type="default" if show_password else "password",
            placeholder="Enter your password",
            key="login_password",
        )

        opt_col1, opt_col2 = st.columns([1, 1])
        with opt_col1:
            remember_me = st.checkbox("Remember Me", key="login_remember_me")
        with opt_col2:
            if st.button("Forgot Password?", type="secondary", width="stretch"):
                st.session_state["show_forgot_password"] = True
                st.rerun()

        if st.button("Enter Your Learning Space →", type="primary", width="stretch"):
            ok, msg, user = authenticate_user(email, password)
            if ok and user is not None:
                _complete_login(user, remember_me=remember_me)
            else:
                st.error(msg)

        st.markdown(
            "<div style='text-align:center; color:#78958A; font-size:0.84rem; margin:0.65rem 0 0.35rem 0;'>"
            "New to ConceptBridge AI?"
            "</div>",
            unsafe_allow_html=True,
        )
        if st.button("Create New Account", type="secondary", width="stretch"):
            st.session_state["auth_mode"] = "register"
            st.rerun()


def _render_register_card() -> None:
    """Render the right-side editorial Registration card."""
    st.markdown(
        """
<div class="cb-auth-card-head">
    <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.4rem;">
        <span class="cb-pill cb-pill-sand">New Learner Profile</span>
        <span style="font-size:0.75rem; color:#78958A; font-weight:600;">English · Kannada · Hindi</span>
    </div>
    <h2 style="font-family:'Newsreader',Georgia,serif; font-size:1.85rem; font-weight:700; color:#142C3A; margin:0 0 0.2rem 0;">
        Create Your Account
    </h2>
    <p style="font-size:0.92rem; color:#252B2A; opacity:0.8; margin:0;">
        Personalize your learning space and preferred explanation language.
    </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        full_name = st.text_input(
            "Full Name",
            placeholder="Ananya Rao",
            key="reg_full_name",
        )
        email = st.text_input(
            "Email Address",
            placeholder="ananya@university.edu",
            key="reg_email",
        )
        preferred_language = st.selectbox(
            "Preferred Language",
            options=list(SUPPORTED_LANGUAGES),
            index=0,
            key="reg_language",
        )

        show_reg_pw = st.checkbox("Show Passwords", key="reg_show_pw")
        pw_mode = "default" if show_reg_pw else "password"

        password = st.text_input(
            "Password",
            type=pw_mode,
            placeholder="Minimum 8 characters with letters & numbers",
            key="reg_password",
        )
        confirm_password = st.text_input(
            "Confirm Password",
            type=pw_mode,
            placeholder="Re-enter your password",
            key="reg_confirm_password",
        )

        if password:
            has_len = len(password) >= 8
            has_alnum = any(c.isalpha() for c in password) and any(c.isdigit() for c in password)
            if has_len and has_alnum:
                st.caption("✓ Password strength: Good (8+ characters with letter & number)")
            else:
                st.caption("• Use at least 8 characters including both a letter and a number")

        if st.button("Create Account & Enter Workspace →", type="primary", width="stretch"):
            ok, msg, user = register_user(
                full_name=full_name,
                email=email,
                password=password,
                confirm_password=confirm_password,
                preferred_language=preferred_language,
            )
            if ok and user is not None:
                _complete_login(user, remember_me=False)
            else:
                st.error(msg)

        st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)
        if st.button("← Back to Login", type="secondary", width="stretch"):
            st.session_state["auth_mode"] = "login"
            st.rerun()


def render_auth_page() -> None:
    """Render the responsive 3D split-screen Login or Registration page."""
    left_col, right_col = st.columns([1.12, 0.95], gap="large")
    with left_col:
        render_auth_3d_showcase()
    with right_col:
        mode = st.session_state.get("auth_mode", "login")
        if mode == "register":
            _render_register_card()
        else:
            _render_login_card()
