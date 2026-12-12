from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from aogx_build.chat_ui import (
    FORMAT_LABELS,
    STACK_LABELS,
    STACK_REASONS,
    resolve_target,
)

ROOT = Path(__file__).resolve().parents[1]


def submission(text, *, mode="auto", target="static-web"):
    return {"id": "first", "text": text, "mode": mode, "target": target, "files": []}


def card(step, value=None, **extra):
    payload = {"id": f"card-{step}-{value}", "files": [], "card": {"step": step, "value": value}}
    payload["card"].update(extra)
    return payload


def start_build_app(monkeypatch, text="buatkan saya aplikasi kasir"):
    """Jalankan app sampai kartu pertama tampil, dengan create_project di-spy."""
    from aogx_build.api import routes

    captured: dict[str, object] = {}

    def fake_create(project):
        captured["project"] = project
        raise RuntimeError("stop before starting a build")

    monkeypatch.setattr(routes, "create_project", fake_create)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogi_think_seconds"] = 0
    app.session_state["aogx_composer"] = submission(text)
    app.run()
    assert not app.exception
    return app, captured


def finish_with_defaults(app):
    app.session_state["aogx_composer"] = card("features", "__confirm")
    app.run()
    app.session_state["aogx_composer"] = card("backend", "local")
    app.run()
    assert not app.exception


def test_card_options_match_product_decisions():
    """Kartu format: tanpa GitHub, HTML Chrome, Python tanpa kata Streamlit."""
    assert set(FORMAT_LABELS) == {"html", "webapp", "streamlit", "source"}
    assert FORMAT_LABELS["html"] == "HTML Chrome"
    assert FORMAT_LABELS["streamlit"] == "Python"
    assert not any("github" in label.lower() for label in FORMAT_LABELS.values())

    # Integrasi GitHub akan jadi fitur tersendiri: jangan disebut di kartu stack.
    assert all("streamlit" not in label.lower() for label in STACK_LABELS.values())
    assert all("streamlit" not in reason.lower() for reason in STACK_REASONS.values())
    assert all("website html" not in reason.lower() for reason in STACK_REASONS.values())
    # Vue belum punya generator, jadi tidak boleh ditawarkan seolah didukung.
    assert "vue" not in STACK_LABELS


def test_resolve_target_follows_chosen_technology():
    assert resolve_target("webapp", "react") == "react"
    assert resolve_target("webapp", "nextjs") == "nextjs"
    assert resolve_target("webapp", "streamlit") == "streamlit-github"
    assert resolve_target("html", "htmlcss") == "static-web"
    # Prefix eksplisit dipertahankan bila pengguna memilih "custom".
    assert resolve_target("webapp", "custom", explicit="flask") == "flask"
    assert resolve_target("webapp", "") == "react"


def test_html_choice_skips_stack_card_and_builds_html(monkeypatch):
    """HTML Chrome sudah menentukan hasil: kartu teknologi tidak ditampilkan."""
    app, captured = start_build_app(monkeypatch)
    assert app.session_state["aogi_wizard"]["step"] == "format"

    app.session_state["aogx_composer"] = card("format", "html")
    app.run()
    assert not app.exception
    wizard = app.session_state["aogi_wizard"]
    assert wizard["step"] == "features"  # melewati kartu "stack"
    assert wizard["answers"] == {"format": "html", "stack": "htmlcss", "stack_via": "format"}

    finish_with_defaults(app)
    assert app.session_state.get("aogi_wizard") is None
    assert captured["project"].target == "static-web"


@pytest.mark.parametrize(
    ("stack", "expected_target"),
    [
        ("react", "react"),
        ("nextjs", "nextjs"),
        ("htmlcss", "static-web"),
        ("streamlit", "streamlit-github"),
    ],
)
def test_stack_choice_selects_matching_generator(monkeypatch, stack, expected_target):
    """Pilihan teknologi harus benar-benar menentukan generator, bukan hanya teks."""
    app, captured = start_build_app(monkeypatch)
    app.session_state["aogx_composer"] = card("format", "webapp")
    app.run()
    assert app.session_state["aogi_wizard"]["step"] == "stack"

    app.session_state["aogx_composer"] = card("stack", stack)
    app.run()
    assert not app.exception
    assert app.session_state["aogi_wizard"]["step"] == "features"

    finish_with_defaults(app)
    assert captured["project"].target == expected_target


def test_cards_do_not_mention_github_or_streamlit():
    """Teks kartu mengikuti keputusan produk: GitHub fitur terpisah, Python saja."""
    from aogx_build.chat_ui import card_html

    format_card = card_html("format", {"answers": {"format": "html"}})
    stack_card = card_html("stack", {"answers": {"format": "webapp", "stack": "react"}})
    assert "GitHub" not in format_card
    assert "Streamlit" not in format_card
    assert "HTML Chrome" in format_card
    assert "Streamlit" not in stack_card
    assert "Vue" not in stack_card
