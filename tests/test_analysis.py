from __future__ import annotations

from aogx_build.agents.base import AgentContext
from aogx_build.agents.debugging import DebuggingAgent
from aogx_build.agents.testing import TestingEngineerAgent
from aogx_build.db import db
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
