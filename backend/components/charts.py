"""Reusable Streamlit chart components with graceful insufficient-data states."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from modules.learning_analytics import DailyActivityPoint, TrendPoint


def render_trend_line_chart(
    points: list[TrendPoint],
    *,
    y_label: str = "Accuracy (%)",
    empty_message: str = "Not enough recorded points to display this trend yet.",
) -> None:
    """Render a time-ordered line chart from verified TrendPoint records."""
    if not points:
        st.info(empty_message)
        return

    df = pd.DataFrame(
        [
            {
                "Step": f"#{p.step} ({p.date_label})",
                y_label: p.accuracy,
                "Label": p.label,
                "Score": f"{p.correct_items}/{p.total_items}",
            }
            for p in points
        ]
    )
    if len(df) == 1:
        st.caption(f"Single data point recorded: **{df.iloc[0]['Label']}** — {df.iloc[0][y_label]:.1f}%")
    st.line_chart(df.set_index("Step")[[y_label]], width="stretch")


def render_activity_bar_chart(
    points: list[DailyActivityPoint],
    *,
    empty_message: str = "No learning activity recorded in this date range.",
) -> None:
    """Render daily activity breakdown across quizzes, practice, and study plan tasks."""
    if not points:
        st.info(empty_message)
        return

    df = pd.DataFrame(
        [
            {
                "Date": p.date,
                "Quizzes": p.quizzes_completed,
                "Practice": p.practice_sessions,
                "Study Tasks": p.study_activities_completed,
            }
            for p in points
        ]
    ).set_index("Date")
    st.bar_chart(df, width="stretch")
