from __future__ import annotations

import streamlit as st

# Sidebar AOGx: panel kaca melayang dengan glow ungu.
# Terbuka (label + ikon) di layar lebar, tertutup (ikon saja) saat dilipat
# atau saat lebar layar <= 760px.

NAV_ITEMS = [
    ("dashboard", "Dashboard", ":material/dashboard:"),
    ("agent", "Agent", ":material/smart_toy:"),
    ("task", "Task", ":material/task_alt:"),
    ("support", "Support", ":material/support_agent:"),
    ("settings", "Settings", ":material/settings:"),
]
DEFAULT_PAGE = "agent"
BREAKPOINT_COLLAPSED = 760  # px, lebar layar acuan untuk sidebar tertutup
PANEL_OPEN = 248  # px, lebar panel saat terbuka
PANEL_CLOSED = 64  # px, lebar panel saat tertutup
MARGIN = 14  # px, jarak panel dari tepi layar
GAP = 18  # px, jarak panel ke konten

LOGO_MARK = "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"


def _offset(panel: int) -> int:
    return panel + MARGIN + GAP


def _collapsed_rules() -> str:
    return (
        f":root{{--sbw:{_offset(PANEL_CLOSED)}px}}"
        f".st-key-aogx_sidebar{{width:{PANEL_CLOSED}px!important;padding:14px 10px!important}}"
        ".aogx-brand .name,.aogx-nav-label{display:none!important}"
        ".aogx-brand{justify-content:center!important}"
        ".st-key-aogx_sidebar button,.st-key-aogx_sidebar button>div,.st-key-aogx_sidebar button>div>span{justify-content:center!important}.st-key-aogx_sidebar button{padding:0!important}"
        ".st-key-aogx_sidebar button [data-testid=\"stMarkdownContainer\"]{display:none!important}"
    )


def _css(open_: bool) -> str:
    base = f"""
:root{{--sbw:{_offset(PANEL_OPEN)}px}}
[data-testid="stMain"]{{margin-left:var(--sbw)!important;width:calc(100% - var(--sbw))!important;transition:margin-left .22s ease,width .22s ease}}
.st-key-aogx_sidebar{{position:fixed!important;z-index:1000;top:{MARGIN}px;left:{MARGIN}px;bottom:{MARGIN}px;width:{PANEL_OPEN}px;
  box-sizing:border-box;padding:16px 12px!important;gap:6px!important;border-radius:22px;
  border:1px solid rgba(255,255,255,.10);
  background:radial-gradient(120% 55% at 0% 100%,rgba(139,92,246,.50),transparent 62%),
    linear-gradient(180deg,rgba(24,26,40,.94),rgba(13,14,23,.96));
  box-shadow:0 18px 50px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.07);
  backdrop-filter:blur(18px);transition:width .22s ease;overflow:hidden}}
.st-key-aogx_sidebar [data-testid="stMarkdownContainer"] p{{margin:0}}
.st-key-aogx_sidebar button>div,.st-key-aogx_sidebar button>div>span{{width:100%;justify-content:flex-start!important;text-align:left!important}}
.aogx-brand{{display:flex;align-items:center;gap:10px;height:40px;margin:0 0 10px 2px}}
.aogx-brand img{{width:30px;height:30px;object-fit:contain;filter:drop-shadow(0 0 10px rgba(139,92,246,.6))}}
.aogx-brand .name{{font-weight:800;font-size:1.25rem;letter-spacing:-.03em;color:#fff}}
.aogx-nav-label{{font-size:.68rem;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:#6f7083;margin:6px 0 4px 12px}}
.st-key-aogx_sidebar button{{width:100%;height:42px;min-height:42px;justify-content:flex-start;gap:12px;padding:0 12px;
  border-radius:12px;border:1.5px solid transparent;background:transparent;color:#b4b5c4;font-weight:500;box-shadow:none}}
.st-key-aogx_sidebar button:hover{{background:rgba(255,255,255,.07);color:#fff;border-color:transparent}}
.st-key-aogx_sidebar button p{{font-size:.92rem;color:inherit}}
.st-key-aogx_sidebar button[data-testid="stBaseButton-primary"]{{background:rgba(139,92,246,.20);border-color:#8b5cf6;color:#fff;
  box-shadow:0 0 0 1px rgba(139,92,246,.25),0 0 18px rgba(139,92,246,.30)}}
.st-key-aogx_nav_toggle{{margin-top:auto}}
.st-key-aogx_nav_toggle button{{color:#8d8ea0}}
[data-testid="stElementContainer"]:has(iframe[title$="aogx_composer"]){{left:calc(50% + var(--sbw)/2)!important;width:min(710px,calc(100vw - var(--sbw) - 32px))!important}}
/* Saat kartu/loader melayang di atas kolom input, area padding transparan
   komposer (124px di atas kotak input) dipotong: iframe tetap menangkap semua
   klik di rect-nya walau latarnya bening, sehingga tombol kartu di area itu
   tidak pernah bisa diklik. clip-path memotong gambar sekaligus hit-test, jadi
   klik tembus ke kartu. Area itu dibiarkan utuh saat tidak ada dock atau saat
   panel lampiran/pengaturan komposer sedang terbuka. */
html.aogi-dock-open:not(.aogi-composer-panel) [data-testid="stElementContainer"]:has(iframe[title$="aogx_composer"]),
html.aogi-dock-open:not(.aogi-composer-panel) [data-testid="stElementContainer"]:has(iframe[title$="aogx_composer"]) iframe{{clip-path:inset(var(--aogi-composer-padtop,124px) 0 0 0)}}
/* Ruang bawah untuk kolom input yang melayang di dasar viewport.
   Komposer tingginya ±300px (124px area panel lampiran/pengaturan + 146px kotak
   input + jeda). Tanpa padding sebanyak itu, baris log/status build terakhir
   tertutup kolom input dan tidak bisa digulir ke atasnya. */
[data-testid="stMainBlockContainer"]{{padding-bottom:var(--aogi-composer-space,300px)!important}}
@media(max-width:{BREAKPOINT_COLLAPSED}px){{.st-key-aogx_nav_toggle{{display:none!important}}}}
"""
    collapsed = _collapsed_rules()
    css = base + ("" if open_ else collapsed)
    return css + f"@media(max-width:{BREAKPOINT_COLLAPSED}px){{{collapsed}}}"


def _go(page: str) -> None:
    st.session_state["aogi_page"] = page


def _toggle() -> None:
    st.session_state["aogi_sidebar_open"] = not st.session_state.get("aogi_sidebar_open", True)


def render_sidebar() -> str:
    """Gambar sidebar dan kembalikan kunci halaman aktif."""
    st.session_state.setdefault("aogi_page", DEFAULT_PAGE)
    st.session_state.setdefault("aogi_sidebar_open", True)
    open_ = bool(st.session_state["aogi_sidebar_open"])
    page = st.session_state["aogi_page"]

    st.markdown(f"<style>{_css(open_)}</style>", unsafe_allow_html=True)
    with st.container(key="aogx_sidebar"):
        st.markdown(
            f'<div class="aogx-brand"><img src="data:image/png;base64,{LOGO_MARK}" alt="AOGx"><span class="name">AOGx</span></div>'
            '<div class="aogx-nav-label">Menu</div>',
            unsafe_allow_html=True,
        )
        for key, label, icon in NAV_ITEMS:
            st.button(
                label,
                key=f"aogx_nav_{key}",
                icon=icon,
                type="primary" if key == page else "secondary",
                use_container_width=True,
                on_click=_go,
                args=(key,),
            )
        st.button(
            "Tutup sidebar" if open_ else "Buka sidebar",
            key="aogx_nav_toggle",
            icon=":material/left_panel_close:" if open_ else ":material/left_panel_open:",
            use_container_width=True,
            on_click=_toggle,
        )
    return st.session_state["aogi_page"]
