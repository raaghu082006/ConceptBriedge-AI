"""Premium Steel Gray design system for ConceptBridge AI.

Dark educational technology interface.

Color System:
- Midnight Charcoal: #171C22  (app background)
- Deep Charcoal:     #202831  (cards, surfaces, sidebar)
- Cool Steel Gray:   #8996A5  (muted text, borders)
- Frost Silver:      #D5DCE3  (body text)
- Soft White:        #F3F5F7  (headings, near-white text)
- Muted Sage:        #71968C  (success, accents)
- Warning Amber:     #D5A66B  (primary actions, alerts)

All component class names are preserved so existing views keep working.
"""

from __future__ import annotations

import html

import streamlit as st

PALETTE = {
    "midnight_charcoal": "#171C22",
    "deep_charcoal": "#202831",
    "cool_steel_gray": "#8996A5",
    "frost_silver": "#D5DCE3",
    "soft_white": "#F3F5F7",
    "muted_sage": "#71968C",
    "warning_amber": "#D5A66B",
    "amber_dim": "#B0864A",
    "sage_dim": "#5E7B72",
    "border_subtle": "rgba(137, 150, 165, 0.18)",
    "border_strong": "rgba(137, 150, 165, 0.35)",
    "surface_tint": "rgba(255, 255, 255, 0.04)",
    "ink_on_surface": "#F3F5F7",
    "muted_on_surface": "#8996A5",
}


def inject_custom_css(hide_sidebar: bool = False, dark_stage: bool = False) -> None:
    """Inject the premium Steel Gray CSS, micro-interactions, and layout rules."""
    sidebar_rule = ""
    if hide_sidebar:
        sidebar_rule = """
section[data-testid="stSidebar"],
button[data-testid="stExpandSidebarButton"],
div[data-testid="stSidebarCollapsedControl"] {
    display: none !important;
}
.block-container {
    padding-top: 1.4rem !important;
    max-width: 1220px !important;
}
"""

    app_bg = PALETTE["midnight_charcoal"]

    st.markdown(
        f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500;6..72,600;6..72,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {{
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    color: {PALETTE['frost_silver']};
}}

.stApp {{
    background-color: {app_bg};
}}

header[data-testid="stHeader"] {{
    background: rgba(23, 28, 34, 0.6);
    backdrop-filter: blur(10px);
    border-bottom: 1px solid {PALETTE['border_subtle']};
}}

#MainMenu {{visibility: hidden;}}
footer {{visibility: hidden;}}

.block-container {{
    padding-top: 1.75rem;
    padding-bottom: 3rem;
    max-width: 1240px;
    animation: cbPageEnter 0.4s ease-out;
}}

{sidebar_rule}

@keyframes cbPageEnter {{
    from {{ opacity: 0; transform: translateY(6px); }}
    to {{ opacity: 1; transform: translateY(0); }}
}}

@keyframes cbGentleFloat {{
    0%, 100% {{ transform: translateY(0px); }}
    50% {{ transform: translateY(-7px); }}
}}

/* Typography */
.cb-serif-title {{
    font-family: 'Newsreader', Georgia, serif;
    letter-spacing: -0.02em;
    color: {PALETTE['soft_white']};
}}

.cb-text-soft {{ color: {PALETTE['frost_silver']}; }}
.cb-text-muted {{ color: {PALETTE['cool_steel_gray']}; }}
.cb-text-sage {{ color: {PALETTE['muted_sage']}; }}
.cb-text-amber {{ color: {PALETTE['warning_amber']}; }}

/* Sidebar: Deep Charcoal anchor with Steel Gray / Amber accents */
section[data-testid="stSidebar"] {{
    background-color: {PALETTE['deep_charcoal']};
    border-right: 1px solid {PALETTE['border_strong']};
}}

section[data-testid="stSidebar"] * {{
    color: {PALETTE['frost_silver']};
}}

section[data-testid="stSidebar"] .stRadio > div {{
    gap: 0.25rem;
}}

section[data-testid="stSidebar"] .stRadio label {{
    background: rgba(255, 255, 255, 0.03);
    border: 1px solid transparent;
    border-radius: 10px;
    padding: 0.56rem 0.85rem;
    transition: all 0.2s ease;
    width: 100%;
    cursor: pointer;
}}

section[data-testid="stSidebar"] .stRadio label:hover {{
    background: rgba(213, 166, 107, 0.14);
    border-color: rgba(213, 166, 107, 0.4);
    transform: translateX(3px);
}}

section[data-testid="stSidebar"] .stRadio label[data-baseweb="radio"] > div:first-child {{
    display: none;
}}

/* Buttons */
.stButton > button[kind="primary"],
.stFormSubmitButton > button[kind="primary"] {{
    background-color: {PALETTE['warning_amber']};
    color: #141C24;
    border: 1px solid {PALETTE['warning_amber']};
    border-radius: 10px;
    padding: 0.62rem 1.3rem;
    font-weight: 700;
    box-shadow: 0 4px 14px rgba(213, 166, 107, 0.2);
    transition: all 0.18s ease;
}}

.stButton > button[kind="primary"]:hover,
.stFormSubmitButton > button[kind="primary"]:hover {{
    background-color: {PALETTE['amber_dim']};
    border-color: {PALETTE['amber_dim']};
    color: #141C24;
    transform: translateY(-1px);
    box-shadow: 0 8px 20px rgba(213, 166, 107, 0.3);
}}

.stButton > button[kind="secondary"] {{
    background-color: {PALETTE['deep_charcoal']};
    color: {PALETTE['frost_silver']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 10px;
    padding: 0.6rem 1.2rem;
    font-weight: 600;
    transition: all 0.18s ease;
}}

.stButton > button[kind="secondary"]:hover {{
    background-color: rgba(137, 150, 165, 0.12);
    border-color: {PALETTE['muted_sage']};
    color: {PALETTE['soft_white']};
    transform: translateY(-1px);
}}

/* Inputs */
div[data-testid="stTextInput"] input,
div[data-testid="stSelectbox"] > div > div,
div[data-testid="stTextArea"] textarea {{
    background-color: {PALETTE['deep_charcoal']} !important;
    color: {PALETTE['frost_silver']} !important;
    border: 1px solid {PALETTE['border_strong']} !important;
    border-radius: 10px !important;
}}

div[data-testid="stTextInput"] input:focus,
div[data-testid="stTextArea"] textarea:focus {{
    border-color: {PALETTE['muted_sage']} !important;
    box-shadow: 0 0 0 2px rgba(113, 150, 140, 0.3) !important;
}}

div[data-testid="stSlider"] [role="slider"] {{
    background: {PALETTE['warning_amber']} !important;
}}

/* File Uploader */
div[data-testid="stFileUploader"] {{
    background-color: {PALETTE['deep_charcoal']};
    border: 1.5px dashed {PALETTE['cool_steel_gray']};
    border-radius: 14px;
    padding: 0.9rem;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
}}

div[data-testid="stFileUploader"]:hover {{
    border-color: {PALETTE['muted_sage']};
    box-shadow: 0 6px 20px rgba(113, 150, 140, 0.1);
}}

/* Editorial Cards */
.cb-card {{
    background-color: {PALETTE['deep_charcoal']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 16px;
    padding: 1.35rem 1.45rem;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.35);
    transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
    color: {PALETTE['frost_silver']};
}}

.cb-card:hover {{
    transform: translateY(-2px);
    box-shadow: 0 14px 36px rgba(0, 0, 0, 0.45);
    border-color: {PALETTE['muted_sage']};
}}

.cb-hero-card {{
    background-color: {PALETTE['deep_charcoal']};
    color: {PALETTE['soft_white']};
    border-radius: 20px;
    padding: 2.2rem 2.4rem;
    border-bottom: 5px solid {PALETTE['warning_amber']};
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.4);
    margin-bottom: 1.25rem;
    border: 1px solid {PALETTE['border_strong']};
}}

.cb-hero-card-soft {{
    background: linear-gradient(160deg, {PALETTE['midnight_charcoal']} 0%, {PALETTE['deep_charcoal']} 100%);
    color: {PALETTE['soft_white']};
    border-radius: 20px;
    padding: 2.2rem 2.4rem;
    border: 1px solid {PALETTE['border_strong']};
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45);
    margin-bottom: 1.25rem;
}}

.cb-metric-card {{
    background-color: {PALETTE['deep_charcoal']};
    border: 1px solid {PALETTE['border_strong']};
    border-top: 3px solid {PALETTE['warning_amber']};
    border-radius: 14px;
    padding: 1.05rem 1.2rem;
    box-shadow: 0 6px 20px rgba(0, 0, 0, 0.3);
    transition: transform 0.18s ease, box-shadow 0.18s ease;
    margin-bottom: 0.75rem;
    color: {PALETTE['frost_silver']};
}}

.cb-metric-card:hover {{
    transform: translateY(-2px);
    box-shadow: 0 12px 26px rgba(0, 0, 0, 0.4);
}}

.cb-metric-card-sage {{
    border-top-color: {PALETTE['muted_sage']};
}}

.cb-metric-card-steel {{
    border-top-color: {PALETTE['cool_steel_gray']};
}}

.cb-metric-label {{
    font-size: 0.74rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: {PALETTE['cool_steel_gray']};
    font-weight: 700;
    margin-bottom: 0.28rem;
}}

.cb-metric-value {{
    font-family: 'Newsreader', Georgia, serif;
    font-size: 2rem;
    font-weight: 700;
    color: {PALETTE['soft_white']};
    line-height: 1.1;
}}

.cb-metric-sub {{
    font-size: 0.8rem;
    color: {PALETTE['cool_steel_gray']};
    margin-top: 0.3rem;
}}

.cb-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.26rem 0.75rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 700;
}}

.cb-pill-amber {{
    background-color: rgba(213, 166, 107, 0.14);
    border: 1px solid {PALETTE['warning_amber']};
    color: {PALETTE['soft_white']};
}}

.cb-pill-sage {{
    background-color: rgba(113, 150, 140, 0.14);
    border: 1px solid {PALETTE['muted_sage']};
    color: {PALETTE['soft_white']};
}}

.cb-pill-steel {{
    background-color: rgba(137, 150, 165, 0.14);
    border: 1px solid {PALETTE['cool_steel_gray']};
    color: {PALETTE['soft_white']};
}}

.cb-pill-sand {{
    background-color: rgba(213, 166, 107, 0.14);
    border: 1px solid {PALETTE['warning_amber']};
    color: {PALETTE['soft_white']};
}}

.cb-pill-sand-dark {{
    background-color: rgba(213, 166, 107, 0.12);
    border: 1px solid {PALETTE['warning_amber']};
    color: {PALETTE['frost_silver']};
}}

.cb-pill-dark {{
    background-color: {PALETTE['deep_charcoal']};
    border: 1px solid {PALETTE['border_strong']};
    color: {PALETTE['frost_silver']};
}}

.cb-section-label {{
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    color: {PALETTE['cool_steel_gray']};
    margin-bottom: 0.18rem;
}}

.cb-section-heading {{
    font-family: 'Newsreader', Georgia, serif;
    font-size: 1.7rem;
    font-weight: 700;
    color: {PALETTE['soft_white']};
    margin: 0 0 0.85rem 0;
    letter-spacing: -0.01em;
}}

.cb-suggestion-card {{
    background-color: {PALETTE['midnight_charcoal']};
    border-left: 4px solid {PALETTE['warning_amber']};
    border-top: 1px solid {PALETTE['border_strong']};
    border-right: 1px solid {PALETTE['border_strong']};
    border-bottom: 1px solid {PALETTE['border_strong']};
    border-radius: 12px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.55rem;
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.35);
    color: {PALETTE['frost_silver']};
}}

.cb-suggestion-card-sage {{
    border-left-color: {PALETTE['muted_sage']};
}}

.cb-reader-highlight {{
    background-color: rgba(213, 166, 107, 0.25);
    color: {PALETTE['soft_white']};
    padding: 0.06rem 0.25rem;
    border-radius: 4px;
    font-weight: 700;
}}

.cb-reader-box {{
    background-color: {PALETTE['midnight_charcoal']};
    border: 1px solid {PALETTE['border_strong']};
    border-radius: 14px;
    padding: 1.2rem 1.35rem;
    line-height: 1.75;
    color: {PALETTE['frost_silver']};
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
}}

.cb-activity-row {{
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.65rem 0.85rem;
    border-radius: 10px;
    background-color: {PALETTE['midnight_charcoal']};
    border: 1px solid {PALETTE['border_subtle']};
    margin-bottom: 0.5rem;
    color: {PALETTE['frost_silver']};
}}

.cb-brand-box {{
    display: flex;
    align-items: center;
    gap: 0.75rem;
    padding: 0.35rem 0.15rem 0.95rem 0.15rem;
    border-bottom: 1px solid {PALETTE['border_strong']};
    margin-bottom: 0.9rem;
}}

/* Empty state */
.cb-empty-state {{
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    padding: 3rem 1rem;
    color: {PALETTE['cool_steel_gray']};
}}
.cb-empty-state .cb-empty-icon {{
    font-size: 2.6rem;
    margin-bottom: 0.9rem;
    opacity: 0.5;
}}
.cb-empty-state h3 {{
    color: {PALETTE['soft_white']};
    font-family: 'Newsreader', Georgia, serif;
    margin: 0 0 0.4rem 0;
}}
.cb-empty-state p {{
    margin: 0;
    font-size: 0.92rem;
    line-height: 1.6;
}}

/* Process step chips (landing page) */
.cb-step-chip {{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.55rem;
    padding: 1rem 0.75rem;
    border-radius: 14px;
    border: 1px solid {PALETTE['border_strong']};
    background: {PALETTE['deep_charcoal']};
    color: {PALETTE['frost_silver']};
    text-align: center;
    transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
    height: 100%;
}}
.cb-step-chip:hover {{
    border-color: {PALETTE['muted_sage']};
    transform: translateY(-2px);
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.35);
}}
.cb-step-chip .cb-step-number {{
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: {PALETTE['midnight_charcoal']};
    border: 2px solid {PALETTE['warning_amber']};
    color: #141C24;
    font-weight: 800;
    font-size: 0.9rem;
    display: flex;
    align-items: center;
    justify-content: center;
}}
.cb-step-chip .cb-step-title {{
    font-weight: 700;
    font-size: 0.88rem;
    color: {PALETTE['soft_white']};
}}
.cb-step-chip .cb-step-desc {{
    font-size: 0.78rem;
    color: {PALETTE['cool_steel_gray']};
    line-height: 1.5;
}}

/* Auth panels (dark) */
.cb-auth-showcase {{
    background: linear-gradient(160deg, {PALETTE['midnight_charcoal']} 0%, {PALETTE['deep_charcoal']} 100%);
    color: {PALETTE['soft_white']};
    border-radius: 22px;
    padding: 2.2rem 2.4rem;
    border-bottom: 5px solid {PALETTE['warning_amber']};
    box-shadow: 0 22px 50px rgba(0, 0, 0, 0.5);
    border: 1px solid {PALETTE['border_strong']};
}}

.cb-auth-card-head {{
    background-color: {PALETTE['deep_charcoal']};
    border: 1px solid {PALETTE['border_strong']};
    border-top: 4px solid {PALETTE['warning_amber']};
    border-radius: 16px;
    padding: 1.5rem 1.7rem 1.2rem 1.7rem;
    margin-bottom: 0.7rem;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
}}

.cb-auth-card-head h2,
.cb-auth-card-head h2 * {{
    color: {PALETTE['soft_white']} !important;
}}

.cb-auth-card-head p {{
    color: {PALETTE['frost_silver']};
}}

/* Accessibility: respect reduced motion */
@media (prefers-reduced-motion: reduce) {{
    *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
    }}
}}

/* Responsive Tablet & Mobile */
@media (max-width: 1024px) {{
    .block-container {{
        padding-left: 1.1rem !important;
        padding-right: 1.1rem !important;
    }}
    .cb-hero-card {{
        padding: 1.5rem 1.4rem;
    }}
}}

@media (max-width: 768px) {{
    .cb-hero-card,
    .cb-hero-card-soft {{
        padding: 1.25rem 1.1rem;
    }}
    .cb-auth-showcase {{
        padding: 1.35rem 1.2rem;
    }}
    .cb-metric-value {{
        font-size: 1.5rem;
    }}
}}
</style>
        """,
        unsafe_allow_html=True,
    )


def brand_logo_svg(size: int = 38, dark_bg: bool = True) -> str:
    """Return a clean bespoke ConceptBridge AI emblem SVG."""
    stroke_main = "#F3F5F7" if dark_bg else "#171C22"
    bg_fill = "rgba(213, 166, 107, 0.14)" if dark_bg else "rgba(23, 28, 34, 0.08)"
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 44 44" fill="none" '
        'xmlns="http://www.w3.org/2000/svg">'
        f'<rect width="44" height="44" rx="12" fill="{bg_fill}" stroke="#D5A66B" stroke-width="1.7"/>'
        f'<path d="M10 29C10 21 15.5 15.5 22 15.5C28.5 15.5 34 21 34 29" '
        f'stroke="{stroke_main}" stroke-width="2.4" stroke-linecap="round"/>'
        '<path d="M15 29C15 24.5 18 21.5 22 21.5C26 21.5 29 24.5 29 29" '
        'stroke="#71968C" stroke-width="1.8" stroke-linecap="round"/>'
        f'<circle cx="11" cy="29" r="3" fill="#D5A66B" stroke="{stroke_main}" stroke-width="1.4"/>'
        f'<circle cx="22" cy="15.5" r="3.2" fill="#78958A" stroke="{stroke_main}" stroke-width="1.4"/>'
        f'<circle cx="33" cy="29" r="3" fill="#D5A66B" stroke="{stroke_main}" stroke-width="1.4"/>'
        '</svg>'
    )


def render_metric_card(
    label: str,
    value: str,
    subtitle: str,
    border_color: str = "#D5A66B",
    variant: str = "amber",
) -> None:
    """Render an editorial metric card with subtle shadow."""
    card_class = "cb-metric-card"
    if variant == "sage":
        card_class = "cb-metric-card cb-metric-card-sage"
    elif variant == "steel":
        card_class = "cb-metric-card cb-metric-card-steel"
    st.markdown(
        f"""
<div class="{card_class}" style="border-top-color:{border_color};">
    <div class="cb-metric-label">{html.escape(label)}</div>
    <div class="cb-metric-value">{html.escape(value)}</div>
    <div class="cb-metric-sub">{html.escape(subtitle)}</div>
</div>
        """,
        unsafe_allow_html=True,
    )
