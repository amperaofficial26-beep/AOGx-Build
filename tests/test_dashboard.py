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
    # Logo resmi AOGx Build (PNG) + logo AOGI tertanam sebagai data URI.
    assert "data:image/png;base64," in body
    assert "Logo resmi AOGx Build" in body
    # Gambar bertema AI tertanam.
    assert "data:image/jpeg;base64," in body
    # Informasi bahwa aplikasi masih dalam proses pengembangan.
    assert "masih dalam proses pengembangan" in body
    assert "Dalam Pengembangan Aktif" in body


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


def test_dashboard_has_interactive_aurora_background():
    app = load_dashboard()
    body = dashboard_body(app)
    assert "aogi-aurora" in body
    assert "auroraA" in body and "auroraB" in body  # animasi drift
    assert "mousemove" in body  # blob mengikuti kursor
    assert body.count("aogi-aurora-blob") >= 8  # lapisan hero + halaman
    # Blob harus tersebar sampai bagian bawah halaman (persen), bukan hanya
    # di dekat atas — agar aurora terlihat di semua posisi gulir.
    assert "aogi-aurora-blob b5" in body
    assert "top:79%" in body and "top:36%" in body
    # Logo resmi dengan cincin glow berputar mengelilinginya.
    assert "aogi-logo-ring" in body and "ringSpin" in body


def test_dashboard_starts_at_top_on_entry():
    app = load_dashboard()
    body = dashboard_body(app)
    assert "FRESH_ENTRY = true" in body
    # Skrip harus men-scroll kontainer gulir internal Streamlit, bukan hanya
    # window (window.scrollTo tidak menggulir stAppViewContainer).
    assert "stAppViewContainer" in body
    assert "scrollAllTop" in body
    # Render ulang di halaman yang sama (toggle sidebar) tidak melompat ke atas.
    next(b for b in app.button if b.key == "aogx_nav_toggle").click()
    app.run()
    assert not app.exception
    assert "FRESH_ENTRY = false" in dashboard_body(app)
    # Keluar lalu kembali: halaman dimulai dari atas lagi.
    next(b for b in app.button if b.key == "aogx_nav_agent").click()
    app.run()
    next(b for b in app.button if b.key == "aogx_nav_dashboard").click()
    app.run()
    assert not app.exception
    assert "FRESH_ENTRY = true" in dashboard_body(app)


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
