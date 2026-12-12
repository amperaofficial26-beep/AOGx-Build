from __future__ import annotations

from aogx_build.agents.base import AgentContext
from aogx_build.agents.debugging import DebuggingAgent
from aogx_build.agents.testing import TestingEngineerAgent
from aogx_build.db import db
from aogx_build.providers.base import ChatResponse
from aogx_build.providers.manager import ProviderManager
from aogx_build.targets.javascript_targets import NEXT_PAGE, REACT_APP, REACT_MAIN
from aogx_build.utils import new_id, now_iso

balance = TestingEngineerAgent._balance_issue


def test_balance_check_accepts_jsx_close_tags():
    """Bug: build React/Next.js selalu gagal karena `</div>` dibaca sebagai regex.

    Lexer lama memperlakukan `/` setelah `<` sebagai awal regex literal, jadi
    `)}` pada `</button>)}` ikut tertelan dan file valid dilaporkan tidak
    seimbang → temuan blocking → build berakhir needs_attention.
    """
    assert balance(REACT_APP) is None
    assert balance(REACT_MAIN) is None
    assert balance(NEXT_PAGE) is None
    assert balance("<p>Don't {items.map((x) => <b key={x}>{x}</b>)}</p>\n") is None
    assert balance("const x = f(<App />);\n") is None
    assert balance("if (a < b) { const r = /[}{]/g; }\n") is None
    assert balance("const s = `hi ${user.name} ${f({a: 1})}`;\n") is None


def test_balance_check_still_detects_broken_code():
    """Perbaikan tidak boleh mematikan pemeriksaan: JS/CSS rusak tetap ketahuan."""
    assert balance("function f() { return 1;\n") == "unclosed '{'"
    assert balance("const a = (1 + 2];\n") == "unmatched ']'"
    assert balance("body { color: red;\n", js=False) == "unclosed '{'"


def test_debugging_without_patch_does_not_claim_a_fix(client, tmp_path):
    project_id = client.post(
        "/api/projects",
        json={"instruction": "buatkan aplikasi kasir", "auto_start": False},
    ).json()["id"]
    db.insert(
        "bugs",
        {
            "id": new_id("bug"),
            "project_id": project_id,
            "title": "Temuan sintetis",
            "description": "Tidak ada patch otomatis untuk temuan ini.",
            "severity": "high",
            "status": "open",
            "created_at": now_iso(),
        },
    )
    events: list[tuple[str, str, str]] = []
    context = AgentContext(
        project={"id": project_id},
        task={"id": "task-debug", "agent": "debugging"},
        workdir=tmp_path,
        providers=ProviderManager(),
        emit=lambda type, message, **kwargs: events.append((type, message, kwargs.get("level", "info"))) or 1,
    )
    result = DebuggingAgent().run(context)

    assert result["status"] == "unresolved"
    assert result["patches"] == []
    # Pesan lama: "Applied safe deterministic fixes ..." padahal tidak ada patch.
    assert "Applied safe deterministic" not in result["diagnosis"]
    assert "manual" in result["diagnosis"]
    unresolved = [message for type, message, _ in events if type == "debugging_unresolved"]
    assert unresolved == [result["diagnosis"]]


def test_extract_json_lenient_handles_raw_newlines_and_truncation():
    from aogx_build.utils import extract_json_lenient

    # Newline mentah di dalam string: JSON ketat gagal, versi toleran berhasil.
    loose = '{"diagnosis": "ok", "patches": [{"path": "a.py", "content": "print(1)\nprint(2)"}]}'
    payload, truncated = extract_json_lenient(loose)
    assert payload["patches"][0]["content"] == "print(1)\nprint(2)"
    assert truncated is False

    # Output terpotong di tengah berkas: ditandai truncated supaya patch
    # terakhir tidak ditulis separuh.
    cut = '{"diagnosis": "x", "patches": [{"path": "a.py", "content": "print(1)"}, {"path": "b.py", "content": "x = ('
    payload, truncated = extract_json_lenient(cut)
    assert truncated is True
    assert [item["path"] for item in payload["patches"]] == ["a.py", "b.py"]


def _debug_context(client, tmp_path):
    project_id = client.post(
        "/api/projects", json={"instruction": "buatkan aplikasi kasir", "auto_start": False}
    ).json()["id"]
    db.insert(
        "bugs",
        {
            "id": new_id("bug"),
            "project_id": project_id,
            "title": "Temuan sintetis",
            "description": "Perbaiki app.py",
            "severity": "high",
            "status": "open",
            "file_path": "app.py",
            "created_at": now_iso(),
        },
    )
    (tmp_path / "app.py").write_text("print('rusak')\n", encoding="utf-8")
    events: list[tuple[str, str, str]] = []
    context = AgentContext(
        project={"id": project_id},
        task={"id": "task-debug", "agent": "debugging"},
        workdir=tmp_path,
        providers=ProviderManager(),
        emit=lambda type, message, **kwargs: events.append((type, message, kwargs.get("level", "info"))) or 1,
    )
    return context, events


def test_debugging_applies_patches_written_with_raw_newlines(client, tmp_path, monkeypatch):
    """Bug: "Patch AI tidak tersedia … Expecting ',' delimiter" — JSON ketat.

    Model menulis newline mentah di dalam `content`, sehingga seluruh patch
    hilang dan build berakhir needs_attention.
    """
    context, events = _debug_context(client, tmp_path)
    context.providers.set_credentials("gemini", "sk-gemini-test-1234567890")
    context.providers.set_routes({"coding": {"provider": "gemini", "model": "gemini-2.5-flash", "fallbacks": []}})
    loose = '{"diagnosis": "perbaiki", "patches": [{"path": "app.py", "content": "print(1)\nprint(2)"}]}'
    monkeypatch.setattr(
        context.providers.providers["gemini"],
        "complete",
        lambda *args, **kwargs: ChatResponse(text=loose, provider="gemini", model="gemini-2.5-flash"),
    )

    result = DebuggingAgent().run(context)

    assert result["status"] == "repaired"
    assert result["patches"] == ["app.py"]
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "print(1)\nprint(2)"


def test_debugging_drops_truncated_patch_instead_of_writing_half_files(client, tmp_path, monkeypatch):
    context, events = _debug_context(client, tmp_path)
    context.providers.set_credentials("gemini", "sk-gemini-test-1234567890")
    context.providers.set_routes({"coding": {"provider": "gemini", "model": "gemini-2.5-flash", "fallbacks": []}})
    (tmp_path / "b.py").write_text("asli()\n", encoding="utf-8")
    cut = (
        '{"diagnosis": "d", "patches": [{"path": "app.py", "content": "print(1)"}, '
        '{"path": "b.py", "content": "separuh('
    )
    monkeypatch.setattr(
        context.providers.providers["gemini"],
        "complete",
        lambda *args, **kwargs: ChatResponse(text=cut, provider="gemini", model="gemini-2.5-flash"),
    )

    result = DebuggingAgent().run(context)

    assert result["status"] == "repaired"
    assert result["patches"] == ["app.py"]
    assert (tmp_path / "b.py").read_text(encoding="utf-8") == "asli()\n"
    assert any(kind == "debug_output_truncated" for kind, _, _ in events)
