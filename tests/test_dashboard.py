from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def load_dashboard() -> AppTest:
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    next(b for b in app.button if b.key == "aogx_nav_dashboard").click()
    app.run()
    return app


def dashboard_body(app: AppTest) -> str:
    html = app.get("html")
    assert len(html) == 1, "dashboard merender tepat satu blok st.html"
    return html[0].body


def test_dashboard_renders_full_landing_page():
    app = load_dashboard()
    assert not app.exception
    assert app.session_state["aogi_page"] == "dashboard"
    body = dashboard_body(app)
    # Konten deskripsi lengkap: apa ini, cara kerja, pembuat AOGI.
    for marker in (
        "AOGx Build",
        "AOGI",
        "Ampera Official Group Ind",
        "Aplikasi apa ini",
        "Bagaimana cara kerjanya",
        "Alur Kerja",
        "Cara Kerja",
        "Get Started",
    ):
        assert marker in body
    # Gambar bertema AI dan logo AOGx tertanam sebagai data URI.
    assert "data:image/jpeg;base64," in body
    assert "data:image/svg+xml;base64," in body  # logo dengan garis glow berjalan
    assert "data:image/png;base64," in body  # logo AOGI (white)


def test_dashboard_has_required_scroll_animations():
    app = load_dashboard()
    body = dashboard_body(app)
    # Velocity skew
    assert "aogi-skew" in body and "skewY" in body
    # Pinned horizontal scroll untuk bagian Alur Kerja
    assert "aogi-hpin" in body and "position:sticky" in body
    # Parallax
    assert "data-para" in body
    # Scrub animation (garis Alur Kerja + garis Cara Kerja)
    assert "aogi-hpin-bar" in body and "aogi-steps-fill" in body
    # Scroll progress indicator
    assert "aogi-sprogress" in body
    # Reveal on scroll
    assert "aogi-reveal" in body and "IntersectionObserver" in body


def test_get_started_button_opens_agent_page():
    app = load_dashboard()
    assert not app.exception
    cta = next(b for b in app.button if b.key == "aogx_dashboard_cta_btn")
    cta.click()
    app.run()
    assert not app.exception
    assert app.session_state["aogi_page"] == "agent"
    # Composer chat kembali tampil di halaman Agent.
    assert len(app.get("component_instance")) == 1


def test_dashboard_hides_chat_composer():
    app = load_dashboard()
    assert len(app.get("component_instance")) == 0
