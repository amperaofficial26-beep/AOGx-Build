from __future__ import annotations

from aogx_build import live_log
from aogx_build.db import create_project_record, db
from aogx_build.events import event_bus
from aogx_build.utils import now_iso


def _project(project_id: str = "proj-live") -> str:
    create_project_record(project_id, "Live", "instruksi uji", "static-web", None, [], 1, 1000, 1.0, 600)
    return project_id


def test_loader_has_logo_and_glow_text():
    html = live_log.loader_html("Writing", "Developer · Develop app")
    assert "aogi-spin" in html and "data:image/png;base64," in html
    assert "Writing" in html and "aogi-glow" in html
    assert "\n" not in html


def test_loader_escapes_detail():
    assert "<script>" not in live_log.loader_html("Thinking", "<script>alert(1)</script>")


def test_verbs_follow_agent():
    assert live_log.verb_for("project_manager") == "Thinking"
    assert live_log.verb_for("researcher") == "Reading"
    assert live_log.verb_for("developer") == "Writing"
    assert live_log.verb_for("testing_engineer") == "Analyzing"
    assert live_log.current_activity([]) == ("Thinking", "")
    assert live_log.current_activity([{"status": "running", "agent": "testing_engineer", "name": "testing"}])[0] == "Analyzing"


def test_css_rotation_is_two_slow_then_five_fast_turns():
    css = live_log.load_css()
    assert "@keyframes aogi-spin" in css and "@keyframes aogi-sweep" in css
    assert "rotate(720deg)" in css  # 2 putaran santai
    assert "rotate(2520deg)" in css  # + 5 putaran cepat
    assert "cubic-bezier(.5,.08,.5,.92)" in css  # kecepatan menyambung halus


def test_assistant_avatar_is_hidden():
    style = (live_log.ROOT / "aogx_build" / "composer" / "style.css").read_text()
    assert 'stChatMessageAvatarAssistant"]{display:none' in style


def test_log_is_built_from_real_events_and_escaped():
    project_id = _project()
    emit = event_bus.emitter(project_id)
    emit("task_started", "developer mulai: develop_application (percobaan 1).")
    emit("task_completed", "develop_application selesai dalam 5 ms.", data={"changed_files": ["app.js", ".env"]})
    emit("test_finished", "Test <b>gagal</b>", level="error")
    db.insert("file_versions", {"project_id": project_id, "path": "app.js", "content": "const x = '<img src=x>';\n\nlet y = 1;", "content_hash": "h", "size": 10, "task_id": None, "change_type": "added", "created_at": now_iso()})
    items = live_log.build_log(project_id)
    assert items[0] == {"kind": "text", "text": "Developer mulai: Develop application"}
    assert [item["path"] for item in items if item["kind"] == "file"] == ["app.js", ".env"]
    html = live_log.render_log_html(project_id)
    assert "\n" not in html and "<b>gagal" not in html and "&lt;b&gt;gagal" in html
    assert "&lt;img src=x&gt;" in html and "<img src=x>" not in html
    assert html.count('class="aogi-code"') == 1  # .env tidak pernah ditampilkan
    assert "aogi-step error" in html
