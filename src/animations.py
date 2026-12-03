"""3D CSS/SVG opening, login-success, logout thank-you, and auth illustrations."""

from __future__ import annotations

import html

import streamlit as st

from src.styles import brand_logo_svg


def _auto_advance_script(button_subtext: str, delay_ms: int) -> str:
    """Safely trigger the matching parent Streamlit button after animation completes."""
    return f"""
<script>
(function() {{
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const waitMs = reduced ? 1200 : {delay_ms};
    setTimeout(function() {{
        try {{
            const buttons = window.parent.document.querySelectorAll('button');
            for (const btn of buttons) {{
                if ((btn.innerText || '').includes('{button_subtext}')) {{
                    btn.click();
                    break;
                }}
            }}
        }} catch (e) {{
            // Manual continue button remains visible as fallback
        }}
    }}, waitMs);
}})();
</script>
"""


def render_opening_animation() -> bool:
    """Render the 0-10s 3D opening welcome sequence. Returns True if user skips."""
    stage_html = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
@import url('https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,600;6..72,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
    background: #142C3A;
    color: #FFFFFF;
    font-family: 'Plus Jakarta Sans', sans-serif;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 510px;
}}
.stage {{
    position: relative;
    width: 100%;
    max-width: 860px;
    height: 495px;
    border-radius: 22px;
    background: radial-gradient(circle at 50% 42%, rgba(213, 166, 107, 0.14) 0%, rgba(20, 44, 58, 0.98) 64%);
    border: 1px solid rgba(213, 166, 107, 0.32);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 28px 24px;
    perspective: 1200px;
    overflow: hidden;
}}

/* 0-2s: Tiny golden particles slowly floating */
.particle {{
    position: absolute;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #D5A66B;
    box-shadow: 0 0 10px rgba(213, 166, 107, 0.7);
    opacity: 0;
    animation: particleDrift 8.5s ease-in-out infinite;
}}
@keyframes particleDrift {{
    0% {{ opacity: 0; transform: translateY(18px) scale(0.7); }}
    18% {{ opacity: 0.75; }}
    55% {{ opacity: 0.9; transform: translateY(-22px) translateX(8px) scale(1); }}
    100% {{ opacity: 0.25; transform: translateY(-44px) translateX(-6px) scale(0.8); }}
}}

/* 2-4s: 3D Educational Book appearing & slowly opening */
.book-wrap {{
    position: relative;
    width: 184px;
    height: 126px;
    transform-style: preserve-3d;
    transform: rotateX(22deg) scale(0.82);
    opacity: 0;
    animation: bookAppear 1.8s ease-out 1.8s forwards;
    margin-bottom: 18px;
    z-index: 3;
}}
@keyframes bookAppear {{
    0% {{ opacity: 0; transform: rotateX(34deg) translateY(26px) scale(0.75); }}
    100% {{ opacity: 1; transform: rotateX(18deg) translateY(0) scale(1); }}
}}
.book-spine {{
    position: absolute;
    left: 50%;
    top: 4px;
    width: 10px;
    height: 118px;
    margin-left: -5px;
    background: #9E7442;
    border-radius: 4px;
    z-index: 5;
}}
.cover-left, .cover-right {{
    position: absolute;
    top: 0;
    width: 90px;
    height: 124px;
    border-radius: 6px;
    border: 1.5px solid #D5A66B;
    backface-visibility: visible;
}}
.cover-left {{
    left: 2px;
    background: linear-gradient(135deg, #1A394B 0%, #142C3A 100%);
    transform-origin: right center;
    transform: rotateY(72deg);
    animation: openLeftCover 1.9s cubic-bezier(0.22, 1, 0.36, 1) 2.2s forwards;
}}
.cover-right {{
    right: 2px;
    background: linear-gradient(225deg, #1A394B 0%, #142C3A 100%);
    transform-origin: left center;
    transform: rotateY(-72deg);
    animation: openRightCover 1.9s cubic-bezier(0.22, 1, 0.36, 1) 2.2s forwards;
}}
.page-inner {{
    position: absolute;
    inset: 6px;
    background: #E8E4D9;
    border-radius: 4px;
    padding: 12px 10px;
    display: flex;
    flex-direction: column;
    gap: 7px;
}}
.page-line {{
    height: 4px;
    border-radius: 3px;
    background: rgba(20, 44, 58, 0.25);
}}
@keyframes openLeftCover {{
    0% {{ transform: rotateY(72deg); }}
    100% {{ transform: rotateY(-18deg); }}
}}
@keyframes openRightCover {{
    0% {{ transform: rotateY(-72deg); }}
    100% {{ transform: rotateY(18deg); }}
}}

/* 4-6s: Knowledge network emerging from the open book */
.network-layer {{
    position: relative;
    width: 320px;
    height: 112px;
    margin-top: -10px;
    margin-bottom: 10px;
    opacity: 0;
    transform: translateY(16px) scale(0.92);
    animation: networkEmerge 1.8s ease-out 4.0s forwards;
    z-index: 4;
}}
@keyframes networkEmerge {{
    0% {{ opacity: 0; transform: translateY(22px) scale(0.86); }}
    100% {{ opacity: 1; transform: translateY(0px) scale(1); }}
}}

/* 6-8s: Brand Name & Tagline */
.brand-block {{
    text-align: center;
    opacity: 0;
    transform: translateY(10px);
    animation: fadeUpText 1.4s ease-out 6.0s forwards;
    z-index: 5;
}}
.brand-title {{
    font-family: 'Newsreader', Georgia, serif;
    font-size: 2.35rem;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: #FFFFFF;
    margin-bottom: 4px;
}}
.brand-sub {{
    font-size: 1.05rem;
    color: #D5A66B;
    font-weight: 600;
    letter-spacing: 0.03em;
}}

/* 8-10s: Welcome Line */
.welcome-line {{
    margin-top: 14px;
    font-size: 0.98rem;
    color: #E8E4D9;
    opacity: 0;
    transform: translateY(8px);
    animation: fadeUpText 1.3s ease-out 8.0s forwards;
    z-index: 5;
}}

@keyframes fadeUpText {{
    0% {{ opacity: 0; transform: translateY(10px); }}
    100% {{ opacity: 1; transform: translateY(0); }}
}}

/* Timeline bar */
.progress-track {{
    position: absolute;
    bottom: 0;
    left: 0;
    width: 100%;
    height: 4px;
    background: rgba(232, 228, 217, 0.14);
}}
.progress-fill {{
    height: 100%;
    width: 0%;
    background: linear-gradient(90deg, #78958A 0%, #D5A66B 100%);
    animation: progressTen 10s linear forwards;
}}
@keyframes progressTen {{
    from {{ width: 0%; }}
    to {{ width: 100%; }}
}}

@media (prefers-reduced-motion: reduce) {{
    .particle, .book-wrap, .cover-left, .cover-right, .network-layer, .brand-block, .welcome-line, .progress-fill {{
        animation: none !important;
        opacity: 1 !important;
        transform: none !important;
    }}
    .cover-left {{ transform: rotateY(-18deg) !important; }}
    .cover-right {{ transform: rotateY(18deg) !important; }}
    .progress-fill {{ width: 100% !important; }}
}}

@media (max-width: 640px) {{
    .brand-title {{ font-size: 1.65rem; }}
    .network-layer {{ width: 260px; }}
}}
</style>
</head>
<body>
<div class="stage">
    <div class="particle" style="top:18%; left:14%; animation-delay:0.1s;"></div>
    <div class="particle" style="top:32%; left:82%; animation-delay:0.4s;"></div>
    <div class="particle" style="top:72%; left:18%; animation-delay:0.8s;"></div>
    <div class="particle" style="top:64%; left:78%; animation-delay:1.1s;"></div>
    <div class="particle" style="top:24%; left:46%; animation-delay:0.6s;"></div>
    <div class="particle" style="top:50%; left:28%; animation-delay:1.4s;"></div>
    <div class="particle" style="top:46%; left:70%; animation-delay:1.7s;"></div>

    <div class="network-layer">
        <svg width="100%" height="100%" viewBox="0 0 320 112" fill="none" xmlns="http://www.w3.org/2000/svg">
            <line x1="160" y1="92" x2="62" y2="54" stroke="#D5A66B" stroke-width="1.6" stroke-opacity="0.72" />
            <line x1="160" y1="92" x2="112" y2="26" stroke="#78958A" stroke-width="1.6" stroke-opacity="0.85" />
            <line x1="160" y1="92" x2="208" y2="26" stroke="#78958A" stroke-width="1.6" stroke-opacity="0.85" />
            <line x1="160" y1="92" x2="258" y2="54" stroke="#D5A66B" stroke-width="1.6" stroke-opacity="0.72" />
            <line x1="62" y1="54" x2="112" y2="26" stroke="#E8E4D9" stroke-width="1.3" stroke-opacity="0.55" />
            <line x1="112" y1="26" x2="208" y2="26" stroke="#D5A66B" stroke-width="1.5" stroke-opacity="0.8" />
            <line x1="208" y1="26" x2="258" y2="54" stroke="#E8E4D9" stroke-width="1.3" stroke-opacity="0.55" />
            <circle cx="160" cy="92" r="6" fill="#D5A66B" stroke="#FFFFFF" stroke-width="1.5" />
            <circle cx="62" cy="54" r="6.5" fill="#78958A" stroke="#FFFFFF" stroke-width="1.5" />
            <circle cx="112" cy="26" r="7" fill="#D5A66B" stroke="#FFFFFF" stroke-width="1.5" />
            <circle cx="208" cy="26" r="7" fill="#D5A66B" stroke="#FFFFFF" stroke-width="1.5" />
            <circle cx="258" cy="54" r="6.5" fill="#78958A" stroke="#FFFFFF" stroke-width="1.5" />
        </svg>
    </div>

    <div class="book-wrap">
        <div class="book-spine"></div>
        <div class="cover-left">
            <div class="page-inner">
                <div class="page-line" style="width:85%;"></div>
                <div class="page-line" style="width:65%;"></div>
                <div class="page-line" style="width:78%;"></div>
                <div class="page-line" style="width:52%;"></div>
            </div>
        </div>
        <div class="cover-right">
            <div class="page-inner">
                <div class="page-line" style="width:80%;"></div>
                <div class="page-line" style="width:72%;"></div>
                <div class="page-line" style="width:60%;"></div>
                <div class="page-line" style="width:76%;"></div>
            </div>
        </div>
    </div>

    <div class="brand-block">
        <div class="brand-title">CONCEPTBRIDGE AI</div>
        <div class="brand-sub">Every Concept Has a Connection.</div>
    </div>
    <div class="welcome-line">Welcome to a smarter way of learning.</div>

    <div class="progress-track"><div class="progress-fill"></div></div>
</div>
{_auto_advance_script("Skip Intro", 10300)}
</body>
</html>
"""
    st.iframe(stage_html, width="stretch", height=520)
    c1, c2, c3 = st.columns([2, 1.4, 2])
    with c2:
        return st.button("Skip Intro →", type="secondary", width="stretch")


def render_login_success_animation(user_name: str) -> bool:
    """Render the 3D knowledge symbol welcome animation after valid login."""
    safe_name = html.escape(user_name.strip()) if user_name else ""
    heading_text = f"Welcome Back, {safe_name}!" if safe_name else "Welcome Back!"

    stage_html = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
@import url('https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,600;6..72,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
    background: #142C3A;
    color: #FFFFFF;
    font-family: 'Plus Jakarta Sans', sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 450px;
}}
.stage {{
    width: 100%;
    max-width: 780px;
    height: 430px;
    border-radius: 22px;
    background: radial-gradient(circle at 50% 38%, rgba(120, 149, 138, 0.22) 0%, #142C3A 68%);
    border: 1px solid rgba(213, 166, 107, 0.38);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 28px;
    perspective: 1000px;
}}
.symbol-3d {{
    position: relative;
    width: 132px;
    height: 132px;
    margin-bottom: 20px;
    transform-style: preserve-3d;
    animation: symbolFloat 3.4s ease-in-out infinite;
}}
@keyframes symbolFloat {{
    0%, 100% {{ transform: translateY(0) rotateY(-8deg); }}
    50% {{ transform: translateY(-8px) rotateY(10deg); }}
}}
.ring-a {{
    position: absolute;
    inset: 0;
    border-radius: 50%;
    border: 2px solid #D5A66B;
    transform: rotateX(62deg);
    animation: spinRing 4.5s linear infinite;
}}
.ring-b {{
    position: absolute;
    inset: 10px;
    border-radius: 50%;
    border: 2px dashed #78958A;
    transform: rotateY(58deg);
    animation: spinRing 5.5s linear infinite reverse;
}}
@keyframes spinRing {{
    from {{ transform: rotateX(62deg) rotateZ(0deg); }}
    to {{ transform: rotateX(62deg) rotateZ(360deg); }}
}}
.core-emblem {{
    position: absolute;
    inset: 30px;
    border-radius: 50%;
    background: #1B3B4D;
    border: 2px solid #D5A66B;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.9rem;
}}
h1 {{
    font-family: 'Newsreader', Georgia, serif;
    font-size: 2.15rem;
    color: #FFFFFF;
    margin-bottom: 8px;
    opacity: 0;
    animation: fadeIn 0.9s ease-out 0.3s forwards;
}}
.sub1 {{
    font-size: 1.05rem;
    color: #D5A66B;
    font-weight: 600;
    margin-bottom: 8px;
    opacity: 0;
    animation: fadeIn 0.9s ease-out 1.0s forwards;
}}
.sub2 {{
    font-size: 0.95rem;
    color: #E8E4D9;
    opacity: 0;
    animation: fadeIn 0.9s ease-out 1.8s forwards;
}}
@keyframes fadeIn {{
    from {{ opacity: 0; transform: translateY(8px); }}
    to {{ opacity: 1; transform: translateY(0); }}
}}
@media (prefers-reduced-motion: reduce) {{
    .symbol-3d, .ring-a, .ring-b, h1, .sub1, .sub2 {{
        animation: none !important;
        opacity: 1 !important;
        transform: none !important;
    }}
}}
</style>
</head>
<body>
<div class="stage">
    <div class="symbol-3d">
        <div class="ring-a"></div>
        <div class="ring-b"></div>
        <div class="core-emblem">✦</div>
    </div>
    <h1>{heading_text}</h1>
    <div class="sub1">Your learning journey continues here.</div>
    <div class="sub2">Let's discover what you know and what you can achieve.</div>
</div>
{_auto_advance_script("Continue to Dashboard", 3600)}
</body>
</html>
"""
    st.iframe(stage_html, width="stretch", height=455)
    c1, c2, c3 = st.columns([1.8, 1.8, 1.8])
    with c2:
        return st.button("Continue to Dashboard →", type="primary", width="stretch")


def render_logout_animation() -> bool:
    """Render the 3D book-closing thank-you animation after logout."""
    stage_html = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
@import url('https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,600;6..72,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
    background: #142C3A;
    color: #FFFFFF;
    font-family: 'Plus Jakarta Sans', sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 465px;
}}
.stage {{
    position: relative;
    width: 100%;
    max-width: 780px;
    height: 445px;
    border-radius: 22px;
    background: radial-gradient(circle at 50% 45%, rgba(213, 166, 107, 0.16) 0%, #142C3A 68%);
    border: 1px solid rgba(213, 166, 107, 0.35);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 28px;
    perspective: 1100px;
    overflow: hidden;
}}
.particle {{
    position: absolute;
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #D5A66B;
    animation: floatAway 3.8s ease-out forwards;
}}
@keyframes floatAway {{
    0% {{ opacity: 0.9; transform: translateY(0) scale(1); }}
    100% {{ opacity: 0; transform: translateY(-130px) translateX(18px) scale(0.4); }}
}}
.book-close-wrap {{
    position: relative;
    width: 168px;
    height: 112px;
    transform-style: preserve-3d;
    transform: rotateX(20deg);
    margin-bottom: 22px;
}}
.spine {{
    position: absolute;
    left: 50%;
    top: 3px;
    width: 10px;
    height: 106px;
    margin-left: -5px;
    background: #9E7442;
    border-radius: 3px;
}}
.c-left, .c-right {{
    position: absolute;
    top: 0;
    width: 82px;
    height: 110px;
    border-radius: 5px;
    border: 1.5px solid #D5A66B;
    background: #1B3B4D;
}}
.c-left {{
    left: 2px;
    transform-origin: right center;
    transform: rotateY(-18deg);
    animation: closeLeft 2.2s ease-in-out 0.3s forwards;
}}
.c-right {{
    right: 2px;
    transform-origin: left center;
    transform: rotateY(18deg);
    animation: closeRight 2.2s ease-in-out 0.3s forwards;
}}
@keyframes closeLeft {{
    0% {{ transform: rotateY(-18deg); }}
    100% {{ transform: rotateY(84deg); }}
}}
@keyframes closeRight {{
    0% {{ transform: rotateY(18deg); }}
    100% {{ transform: rotateY(-84deg); }}
}}
h1 {{
    font-family: 'Newsreader', Georgia, serif;
    font-size: 2.2rem;
    letter-spacing: 0.06em;
    color: #D5A66B;
    margin-bottom: 8px;
    opacity: 0;
    animation: fadeUp 0.9s ease-out 0.4s forwards;
}}
.line1 {{ font-size: 1.05rem; color: #FFFFFF; font-weight: 600; margin-bottom: 6px; opacity: 0; animation: fadeUp 0.9s ease-out 1.0s forwards; }}
.line2 {{ font-size: 0.95rem; color: #E8E4D9; margin-bottom: 12px; opacity: 0; animation: fadeUp 0.9s ease-out 1.6s forwards; }}
.line3 {{ font-size: 1.08rem; color: #78958A; font-weight: 700; opacity: 0; animation: fadeUp 0.9s ease-out 2.3s forwards; }}
@keyframes fadeUp {{
    from {{ opacity: 0; transform: translateY(8px); }}
    to {{ opacity: 1; transform: translateY(0); }}
}}
@media (prefers-reduced-motion: reduce) {{
    .particle, .c-left, .c-right, h1, .line1, .line2, .line3 {{
        animation: none !important;
        opacity: 1 !important;
        transform: none !important;
    }}
}}
</style>
</head>
<body>
<div class="stage">
    <div class="particle" style="top:58%; left:44%;"></div>
    <div class="particle" style="top:60%; left:52%; animation-delay:0.25s;"></div>
    <div class="particle" style="top:55%; left:48%; animation-delay:0.45s;"></div>
    <div class="particle" style="top:62%; left:57%; animation-delay:0.65s;"></div>

    <div class="book-close-wrap">
        <div class="spine"></div>
        <div class="c-left"></div>
        <div class="c-right"></div>
    </div>

    <h1>THANK YOU!</h1>
    <div class="line1">Thank you for learning with ConceptBridge AI.</div>
    <div class="line2">Every step forward is a new achievement.</div>
    <div class="line3">See You Again!</div>
</div>
{_auto_advance_script("Return to Login", 4000)}
</body>
</html>
"""
    st.iframe(stage_html, width="stretch", height=470)
    c1, c2, c3 = st.columns([1.8, 1.8, 1.8])
    with c2:
        return st.button("Return to Login →", type="primary", width="stretch")


def render_auth_3d_showcase() -> None:
    """Render the Midnight Teal & Warm Sand 3D educational panel on auth pages."""
    st.markdown(
        f"""
<div class="cb-auth-showcase">
    <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:0.6rem; margin-bottom:1rem;">
        <div style="display:flex; align-items:center; gap:0.75rem;">
            {brand_logo_svg(40, dark_bg=True)}
            <div>
                <div style="font-size:1.12rem; font-weight:700; color:#FFFFFF; line-height:1.15;">
                    ConceptBridge AI
                </div>
                <div style="font-size:0.74rem; color:#D5A66B; font-weight:600;">
                    Every Concept Has a Connection
                </div>
            </div>
        </div>
        <span class="cb-pill cb-pill-sand-dark">CODERUSH 2026</span>
    </div>
    <h1 style="font-family:'Newsreader',Georgia,serif; font-size:2.15rem; font-weight:700; line-height:1.15; color:#FFFFFF; margin:0 0 0.75rem 0;">
        Bridge Your Knowledge Gaps.<br/>
        <span style="color:#D5A66B;">Unlock Your Potential.</span>
    </h1>
    <p style="font-size:0.97rem; line-height:1.6; color:#E8E4D9; margin:0 0 1.25rem 0;">
        Your personal AI learning companion that understands what you know and helps you master what you don't.
    </p>
    <div style="background:rgba(255,255,255,0.05); border:1px solid rgba(213,166,107,0.28); border-radius:16px; padding:1.2rem; text-align:center;">
        <svg width="240" height="150" viewBox="0 0 260 160" fill="none" xmlns="http://www.w3.org/2000/svg" style="animation: cbGentleFloat 5s ease-in-out infinite;">
            <line x1="130" y1="86" x2="54" y2="42" stroke="#D5A66B" stroke-width="1.6" stroke-dasharray="4 3"/>
            <line x1="130" y1="86" x2="206" y2="42" stroke="#D5A66B" stroke-width="1.6" stroke-dasharray="4 3"/>
            <line x1="130" y1="86" x2="46" y2="124" stroke="#78958A" stroke-width="1.6"/>
            <line x1="130" y1="86" x2="214" y2="124" stroke="#78958A" stroke-width="1.6"/>
            <rect x="86" y="64" width="88" height="58" rx="8" fill="#1B3B4D" stroke="#D5A66B" stroke-width="2"/>
            <line x1="130" y1="64" x2="130" y2="122" stroke="#D5A66B" stroke-width="1.6"/>
            <rect x="94" y="72" width="30" height="42" rx="3" fill="#E8E4D9"/>
            <rect x="136" y="72" width="30" height="42" rx="3" fill="#E8E4D9"/>
            <circle cx="54" cy="42" r="8" fill="#D5A66B" stroke="#FFFFFF" stroke-width="1.5"/>
            <circle cx="206" cy="42" r="8" fill="#D5A66B" stroke="#FFFFFF" stroke-width="1.5"/>
            <circle cx="46" cy="124" r="7" fill="#78958A" stroke="#FFFFFF" stroke-width="1.5"/>
            <circle cx="214" cy="124" r="7" fill="#78958A" stroke="#FFFFFF" stroke-width="1.5"/>
            <circle cx="130" cy="24" r="9" fill="#78958A" stroke="#D5A66B" stroke-width="2"/>
            <line x1="130" y1="64" x2="130" y2="33" stroke="#E8E4D9" stroke-width="1.6"/>
        </svg>
        <div style="display:flex; justify-content:center; flex-wrap:wrap; gap:0.5rem; margin-top:0.4rem;">
            <span class="cb-pill cb-pill-sand-dark">Smart PDF Reader</span>
            <span class="cb-pill cb-pill-sand-dark">Concept Map</span>
            <span class="cb-pill cb-pill-sand-dark">Kannada · English · Hindi</span>
        </div>
    </div>
</div>
        """,
        unsafe_allow_html=True,
    )
