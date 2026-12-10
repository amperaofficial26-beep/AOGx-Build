from __future__ import annotations

import base64
from pathlib import Path

from streamlit.testing.v1 import AppTest

from aogx_build.api.routes import list_projects

ROOT = Path(__file__).resolve().parents[1]


def submission(text, *, mode="auto", target="static-web", files=None, id="first", regen=False):
    data = {"id": id, "text": text, "mode": mode, "target": target, "files": files or []}
    if regen:
        data["regen"] = True
    return data


def test_streamlit_chat_console_loads_without_exception():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    assert not app.exception
    assert len(app.get("component_instance")) == 1
    assert any("Want to build an app or design something today?" in item.value for item in app.markdown)


def test_normal_chat_does_not_create_project():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    before = len(list_projects())
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?")
    app.run()
    assert not app.exception
    assert len(list_projects()) == before
    assert [m["role"] for m in app.session_state["aogi_messages"]] == ["user", "assistant"]


def test_chat_mode_and_attachment_context():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    before = len(list_projects())
    files = [{"name": "notes.txt", "type": "text/plain", "data": base64.b64encode(b"project details").decode()}]
    app.session_state["aogx_composer"] = submission("buat aplikasi web", mode="chat", files=files)
    app.run()
    assert not app.exception
    assert len(list_projects()) == before
    assert "project details" in app.session_state["aogi_messages"][0]["context"]
    app.run()
    assert len(app.session_state["aogi_messages"]) == 2  # no duplicate submission on rerun


def test_binary_attachment_is_not_claimed_to_be_read():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    files = [{"name": "data.pdf", "type": "application/pdf", "data": base64.b64encode(b"test").decode()}]
    app.session_state["aogx_composer"] = submission("Apa isi file ini?", files=files)
    app.run()
    assert not app.exception
    assert "belum dapat dianalisis" in app.session_state["aogi_messages"][-1]["content"]


def test_build_mode_uses_target_and_file_context(monkeypatch):
    from aogx_build.api import routes

    captured = {}

    def fake_create(project):
        captured["project"] = project
        raise RuntimeError("stop before starting a build")

    monkeypatch.setattr(routes, "create_project", fake_create)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    files = [{"name": "spec.md", "type": "text/plain", "data": base64.b64encode(b"Feature A").decode()}]
    app.session_state["aogx_composer"] = submission("Dashboard untuk toko", mode="build", target="react", files=files)
    app.run()
    assert not app.exception
    assert captured["project"].target == "react"
    assert "Feature A" in captured["project"].instruction


def test_large_text_attachment_is_bounded_and_warned():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    files = [{"name": "long.txt", "type": "text/plain", "data": base64.b64encode(b"x" * 25000).decode()}]
    app.session_state["aogx_composer"] = submission("Ringkas", files=files)
    app.run()
    assert not app.exception
    assert len(app.session_state["aogi_messages"][0]["attachments"][0]["text"]) == 20000
    assert "20.000 karakter" in app.session_state["aogi_messages"][-1]["content"]


def test_assistant_messages_carry_reveal_marker_and_action_bar():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?")
    app.run()
    assert not app.exception
    values = [item.value for item in app.markdown]
    assert any('class="aogi-msg aogi-reveal"' in value for value in values)
    assert any('data-role="user"' in value for value in values)
    assert any('class="aogi-actions"' in value for value in values)
    assert any("aogi-ts" in value for value in values)


def test_regenerate_reuses_last_user_message():
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?", id="first")
    app.run()
    assert not app.exception
    assert [m["role"] for m in app.session_state["aogi_messages"]] == ["user", "assistant"]
    app.session_state["aogx_composer"] = submission("Halo, apa kabar?", id="second", regen=True)
    app.run()
    assert not app.exception
    roles = [m["role"] for m in app.session_state["aogi_messages"]]
    assert roles == ["user", "assistant"]  # tidak ada pesan user duplikat


def test_write_panel_html_streams_lines_then_closes():
    from aogx_build.chat_ui import write_panel_html

    result = write_panel_html("app.py", ["def hi():", "", "<script>x</script>"])
    assert result is not None
    html, duration = result
    assert "\n" not in html  # satu baris agar aman dirender st.markdown
    assert "--aogi-write-dur:" in html
    assert "app.py" in html  # logo loading + nama file di kepala panel
    assert html.count("aogi-write-line") == 3
    assert "animation-delay:0.00s" in html and "animation-delay:0.20s" in html
    assert "&lt;script&gt;" in html and "<script>" not in html  # konten di-escape
    assert duration >= 2.4
    assert write_panel_html("app.py", []) is None
