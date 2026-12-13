from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]


def load():
    return AppTest.from_file(ROOT / "app.py", default_timeout=30).run()


def button(app, key):
    return next(item for item in app.button if item.key == key)


def test_sidebar_has_five_pages_and_agent_is_default():
    app = load()
    assert not app.exception
    keys = [item.key for item in app.button]
    assert keys[:5] == [f"aogx_nav_{name}" for name in ("dashboard", "agent", "task", "support", "settings")]
    assert app.session_state["aogi_page"] == "agent"
    assert len(app.get("component_instance")) == 1


def test_non_agent_pages_hide_the_chat():
    app = load()
    for name in ("dashboard", "task", "support", "settings"):
        button(app, f"aogx_nav_{name}").click()
        app.run()
        assert not app.exception
        assert app.session_state["aogi_page"] == name
        assert len(app.get("component_instance")) == 0
    button(app, "aogx_nav_agent").click()
    app.run()
    assert len(app.get("component_instance")) == 1


def test_sidebar_toggle_flips_state():
    app = load()
    assert app.session_state["aogi_sidebar_open"] is True
    button(app, "aogx_nav_toggle").click()
    app.run()
    assert app.session_state["aogi_sidebar_open"] is False
