"""Lightweight 3D SVG & CSS perspective showcase for ConceptBridge AI auth screens."""

from __future__ import annotations

import streamlit as st

from src.styles import brand_logo_svg


def _brain_nodes_svg() -> str:
    """Return a glowing layered SVG brain connected to digital knowledge nodes."""
    return (
        '<svg width="215" height="215" viewBox="0 0 240 240" fill="none" '
        'xmlns="http://www.w3.org/2000/svg">'
        '<defs>'
        '<radialGradient id="brainGlow" cx="50%" cy="50%" r="50%">'
        '<stop offset="0%" stop-color="#3B82F6" stop-opacity="0.55"/>'
        '<stop offset="60%" stop-color="#8B5CF6" stop-opacity="0.22"/>'
        '<stop offset="100%" stop-color="#060B18" stop-opacity="0"/>'
        '</radialGradient>'
        '<linearGradient id="brainStroke" x1="40" y1="40" x2="200" y2="200" gradientUnits="userSpaceOnUse">'
        '<stop offset="0%" stop-color="#22D3EE"/>'
        '<stop offset="50%" stop-color="#60A5FA"/>'
        '<stop offset="100%" stop-color="#A78BFA"/>'
        '</linearGradient>'
        '</defs>'
        '<circle cx="120" cy="120" r="96" fill="url(#brainGlow)"/>'
        # Neural connection lines to digital nodes
        '<line x1="120" y1="115" x2="42" y2="62" stroke="#22D3EE" stroke-opacity="0.55" stroke-width="1.8" stroke-dasharray="4 4"/>'
        '<line x1="120" y1="115" x2="198" y2="60" stroke="#A78BFA" stroke-opacity="0.55" stroke-width="1.8" stroke-dasharray="4 4"/>'
        '<line x1="120" y1="125" x2="38" y2="178" stroke="#60A5FA" stroke-opacity="0.55" stroke-width="1.8"/>'
        '<line x1="120" y1="125" x2="200" y2="176" stroke="#22D3EE" stroke-opacity="0.55" stroke-width="1.8"/>'
        '<line x1="120" y1="80" x2="120" y2="28" stroke="#A78BFA" stroke-opacity="0.6" stroke-width="1.8"/>'
        # Brain hemispheres stylized geometry
        '<path d="M118 68C95 68 80 82 78 98C66 102 60 114 63 127C60 142 70 158 86 161'
        'C92 172 106 177 118 173V68Z" fill="rgba(59,130,246,0.22)" stroke="url(#brainStroke)" stroke-width="2.4"/>'
        '<path d="M122 68C145 68 160 82 162 98C174 102 180 114 177 127C180 142 170 158 154 161'
        'C148 172 134 177 122 173V68Z" fill="rgba(139,92,246,0.22)" stroke="url(#brainStroke)" stroke-width="2.4"/>'
        # Synaptic internal pathways
        '<path d="M92 98C99 108 92 120 104 128M84 134C96 134 102 146 112 146" '
        'stroke="#22D3EE" stroke-width="1.9" stroke-linecap="round"/>'
        '<path d="M148 98C141 108 148 120 136 128M156 134C144 134 138 146 128 146" '
        'stroke="#A78BFA" stroke-width="1.9" stroke-linecap="round"/>'
        # Glowing brain nodes
        '<circle cx="120" cy="118" r="7" fill="#22D3EE" stroke="#F8FAFC" stroke-width="2"/>'
        '<circle cx="98" cy="103" r="4.5" fill="#60A5FA"/>'
        '<circle cx="142" cy="103" r="4.5" fill="#A78BFA"/>'
        '<circle cx="104" cy="140" r="4.5" fill="#22D3EE"/>'
        '<circle cx="136" cy="140" r="4.5" fill="#60A5FA"/>'
        # Outer digital knowledge nodes
        '<circle cx="42" cy="62" r="7" fill="#0B1226" stroke="#22D3EE" stroke-width="2.4"/>'
        '<circle cx="198" cy="60" r="7" fill="#0B1226" stroke="#A78BFA" stroke-width="2.4"/>'
        '<circle cx="38" cy="178" r="7" fill="#0B1226" stroke="#60A5FA" stroke-width="2.4"/>'
        '<circle cx="200" cy="176" r="7" fill="#0B1226" stroke="#22D3EE" stroke-width="2.4"/>'
        '<circle cx="120" cy="28" r="7" fill="#0B1226" stroke="#A78BFA" stroke-width="2.4"/>'
        '</svg>'
    )


def render_3d_auth_showcase() -> None:
    """Render the left-side 3D hero panel for Login and Registration pages."""
    html_block = (
        '<div class="cb-3d-shell">'
        '<div class="cb-particle" style="top:18%; left:14%;"></div>'
        '<div class="cb-particle" style="top:72%; left:86%; background:#A78BFA; box-shadow:0 0 12px #A78BFA;"></div>'
        '<div class="cb-particle" style="top:34%; left:90%; background:#3B82F6; box-shadow:0 0 12px #3B82F6;"></div>'
        '<div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:0.6rem; margin-bottom:1.1rem;">'
        '<div style="display:flex; align-items:center; gap:0.75rem;">'
        f'{brand_logo_svg(40)}'
        '<div>'
        '<div style="font-size:1.15rem; font-weight:800; color:#F8FAFC; line-height:1.1;">ConceptBridge AI</div>'
        '<div style="font-size:0.74rem; color:#22D3EE; font-weight:600;">Adaptive Learning Intelligence</div>'
        '</div>'
        '</div>'
        '<span class="cb-pill cb-pill-purple">AI Concept-Gap Engine</span>'
        '</div>'
        '<h1 style="font-size:2.15rem; font-weight:800; line-height:1.16; letter-spacing:-0.025em; margin:0 0 0.85rem 0;">'
        '<span class="cb-gradient-text">Bridge Your Knowledge Gaps.</span><br/>'
        '<span style="color:#F8FAFC;">Unlock Your Potential.</span>'
        '</h1>'
        '<p style="font-size:0.98rem; line-height:1.6; color:#CBD5E1; margin:0 0 0.4rem 0; max-width:520px;">'
        'Your personal AI learning companion that understands what you know and helps you master what you don\'t.'
        '</p>'
        '<div class="cb-3d-stage">'
        '<div class="cb-orbit-ring"></div>'
        '<div class="cb-orbit-ring-2"></div>'
        '<div class="cb-float-chip cb-chip-tl">📚 Study Materials &amp; PDFs</div>'
        '<div class="cb-float-chip cb-chip-tr">🕸️ Neural Knowledge Map</div>'
        '<div class="cb-float-chip cb-chip-bl">📊 Learning Diagrams</div>'
        '<div class="cb-float-chip cb-chip-br">✨ AI Gap Recovery</div>'
        '<div class="cb-brain-3d-wrap">'
        f'{_brain_nodes_svg()}'
        '</div>'
        '</div>'
        '<div style="display:flex; flex-wrap:wrap; gap:0.55rem; margin-top:0.85rem;">'
        '<span class="cb-pill cb-pill-blue">PDF Concept Extraction</span>'
        '<span class="cb-pill cb-pill-cyan">Prerequisite Graph</span>'
        '<span class="cb-pill cb-pill-purple">Personalized Recovery</span>'
        '</div>'
        '</div>'
    )
    st.markdown(html_block, unsafe_allow_html=True)
