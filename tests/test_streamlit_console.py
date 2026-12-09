from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from aogx_build.api.routes import list_projects


def test_streamlit_chat_console_loads_without_exception():
    root = Path(__file__).resolve().parents[1]
    app = AppTest.from_file(root / "app.py", default_timeout=30).run()
    assert not app.exception
    assert len(app.chat_input) == 1
    assert any("Mau ngobrol atau membuat aplikasi?" in item.value for item in app.markdown)


def test_normal_chat_does_not_create_project():
    root = Path(__file__).resolve().parents[1]
    app = AppTest.from_file(root / "app.py", default_timeout=30).run()
    before = len(list_projects())

    app.chat_input[0].set_value("Halo, apa kabar?").run()

    assert not app.exception
    assert len(list_projects()) == before
