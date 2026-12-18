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
from functools import lru_cache
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = Path(__file__).resolve().parent / "dashboard_page.html"
ASSETS = ROOT / "assets"


@lru_cache(maxsize=8)
def _data_uri(path_str: str, mime: str) -> str:
    """Data URI base64 untuk aset gambar.

    Di-cache: dashboard_html() dipanggil pada setiap rerun Streamlit
    (mis. toggle sidebar), dan meng-encode ulang ~500 KB gambar tiap kali
    memboroskan CPU. Aset gambar jarang berubah; restart proses cukup
    untuk memuat ulang bila file diganti.
    """
    path = Path(path_str)
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def dashboard_html(*, fresh_entry: bool = True) -> str:
    """HTML lengkap halaman dashboard dengan aset gambar tertanam (base64).

    ``fresh_entry`` menandai render pertama saat pengguna memasuki halaman
    dashboard: skrip akan mengembalikan scroll ke atas halaman. Render ulang
    (mis. membuka/menutup sidebar) memakai ``False`` agar posisi baca tidak
    melompat.
    """
    html = TEMPLATE_PATH.read_text(encoding="utf-8")
    substitutions = {
        "%%HERO%%": _data_uri(str(ASSETS / "dashboard" / "hero-ai.jpg"), "image/jpeg"),
        "%%AGENTS%%": _data_uri(str(ASSETS / "dashboard" / "ai-agents.jpg"), "image/jpeg"),
        "%%WORKFLOW%%": _data_uri(str(ASSETS / "dashboard" / "ai-workflow.jpg"), "image/jpeg"),
        "%%LOGO_WHITE%%": _data_uri(str(ASSETS / "aogx-logo-white.png"), "image/png"),
        "%%FRESH%%": "true" if fresh_entry else "false",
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
    fresh_entry = not st.session_state.get("aogi_dashboard_seen")
    st.session_state["aogi_dashboard_seen"] = True
    with st.container(key="aogx_dashboard_cta"):
        st.button(
            "Get Started — buka halaman Agent",
            key="aogx_dashboard_cta_btn",
            on_click=_goto_agent,
        )
    st.html(dashboard_html(fresh_entry=fresh_entry), unsafe_allow_javascript=True)
