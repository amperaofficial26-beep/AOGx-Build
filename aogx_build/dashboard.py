"""Halaman Dashboard untuk console Streamlit AOGx Build.

Halaman ini adalah landing page interaktif yang menjelaskan aplikasi AOGx
Build: apa itu, cara kerjanya, siapa pembuatnya (AOGI — Ampera Official Group
Ind.), lengkap dengan logo AOGx yang bercahaya, gambar bertema AI, tombol Get
Started menuju halaman Agent, serta animasi scroll (velocity skew, pinned
horizontal scroll "Alur Kerja", parallax, scrub, scroll progress, dan reveal
on scroll).

Konten dirender lewat ``st.html(..., unsafe_allow_javascript=True)`` sehingga
CSS/JS animasi berjalan langsung di halaman Streamlit tanpa iframe.
"""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = Path(__file__).resolve().parent / "dashboard_page.html"
ASSETS = ROOT / "assets"

# Logo AOGx Build (pola hexagon + glyph "A" dari favicon.svg) dengan garis
# glow berjalan yang mengikuti pola logo: stroke segment animasi menyusuri
# outline hexagon lalu glyph A secara berulang.
LOGO_GLOW_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
<stop stop-color="#7c3aed"/><stop offset=".55" stop-color="#4f46e5"/><stop offset="1" stop-color="#06b6d4"/>
</linearGradient>
<linearGradient id="trace" x1="0" y1="0" x2="1" y2="1">
<stop stop-color="#67e8f9"/><stop offset=".5" stop-color="#ffffff"/><stop offset="1" stop-color="#c4b5fd"/>
</linearGradient>
<filter id="glow" x="-60%" y="-60%" width="220%" height="220%">
<feGaussianBlur stdDeviation="2" result="b"/>
<feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
</filter>
<style>
.t1{stroke-dasharray:16 84;animation:trace 3.8s linear infinite}
.t2{stroke-dasharray:13 87;animation:trace 3.8s linear infinite;animation-delay:1.2s}
@keyframes trace{from{stroke-dashoffset:0}to{stroke-dashoffset:-100}}
</style>
</defs>
<rect width="64" height="64" rx="18" fill="url(#bg)"/>
<path d="M32 10 51 20v24L32 54 13 44V20Z" fill="none" stroke="#fff" stroke-opacity=".92" stroke-width="3"/>
<path d="m22 40 10-19 10 19M26 32h12" fill="none" stroke="#fff" stroke-opacity=".92" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
<path class="t1" d="M32 10 51 20v24L32 54 13 44V20Z" pathLength="100" fill="none" stroke="url(#trace)" stroke-width="3.8" stroke-linecap="round" filter="url(#glow)"/>
<path class="t2" d="m22 40 10-19 10 19M26 32h12" pathLength="100" fill="none" stroke="url(#trace)" stroke-width="3.8" stroke-linecap="round" stroke-linejoin="round" filter="url(#glow)"/>
</svg>"""


def _data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def _logo_svg_uri() -> str:
    raw = LOGO_GLOW_SVG.encode("utf-8")
    return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")


def dashboard_html() -> str:
    """HTML lengkap halaman dashboard dengan aset gambar tertanam (base64)."""
    html = TEMPLATE_PATH.read_text(encoding="utf-8")
    substitutions = {
        "%%HERO%%": _data_uri(ASSETS / "dashboard" / "hero-ai.jpg", "image/jpeg"),
        "%%AGENTS%%": _data_uri(ASSETS / "dashboard" / "ai-agents.jpg", "image/jpeg"),
        "%%WORKFLOW%%": _data_uri(ASSETS / "dashboard" / "ai-workflow.jpg", "image/jpeg"),
        "%%LOGO_SVG%%": _logo_svg_uri(),
        "%%LOGO_WHITE%%": _data_uri(ASSETS / "aogx-logo-white.png", "image/png"),
    }
    for marker, value in substitutions.items():
        html = html.replace(marker, value)
    return html


def _goto_agent() -> None:
    st.session_state["aogi_page"] = "agent"


def render_dashboard() -> None:
    """Gambar halaman dashboard beserta tombol Get Started tersembunyi.

    Tombol Streamlit tersembunyi dipakai sebagai jembatan navigasi: skrip
    dashboard meng-kliknya lewat DOM saat pengguna menekan tombol Get Started,
    sehingga sesi berpindah ke halaman Agent tanpa reload.
    """
    with st.container(key="aogx_dashboard_cta"):
        st.button(
            "Get Started — buka halaman Agent",
            key="aogx_dashboard_cta_btn",
            on_click=_goto_agent,
        )
    st.html(dashboard_html(), unsafe_allow_javascript=True)
