from __future__ import annotations

import json
from pathlib import Path

from aogx_build.agents.base import AgentContext
from aogx_build.agents.debugging import DebuggingAgent
from aogx_build.agents.release import ReleaseManagerAgent
from aogx_build.agents.reviewer import CodeReviewerAgent
from aogx_build.db import db
from aogx_build.providers.base import ChatResponse
from aogx_build.providers.manager import ProviderManager
from aogx_build.utils import is_code_path, json_dumps, new_id, now_iso


class _FakeProvider(ProviderManager):
    """Provider manager palsu: hanya route review, jawabannya bisa diatur."""

    def __init__(self, findings: list[dict] | None = None):
        super().__init__()
        self.findings = findings or []

    def has_route(self, capability: str) -> bool:  # type: ignore[override]
        return capability == "review"

    def complete(self, *args, **kwargs):  # type: ignore[override]
        return ChatResponse(
            text=json.dumps({"findings": self.findings}),
            provider="fake",
            model="fake-reviewer",
        )


def _context(tmp_path: Path, providers: ProviderManager | None = None, project_id: str = "proj-scope") -> AgentContext:
    return AgentContext(
        project={"id": project_id},
        task={"id": "task-review", "agent": "code_reviewer"},
        workdir=tmp_path,
        providers=providers or ProviderManager(),
        emit=lambda *args, **kwargs: 0,
        specification={},
    )


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_eval_mentioned_in_docs_and_markdown_is_not_a_finding(client, tmp_path):
    """Laporan riset yang kebetulan menyebut eval()/exec() bukan temuan keamanan."""
    _write(tmp_path, "docs/research.md", "# Riset\n\nContoh berbahaya: eval() dan exec().\nJangan pakai eval(input_user).\n")
    _write(tmp_path, "README.md", "Hindari eval() di produksi.\n")
    _write(tmp_path, "BUG_REPORT.md", "Temuan lama menyebut eval().\n")

    findings = CodeReviewerAgent()._static_review(_context(tmp_path))

    assert findings == []


def test_real_eval_call_in_app_code_is_one_blocking_finding(client, tmp_path):
    _write(tmp_path, "app.py", "def hitung(ekspresi):\n    return eval(ekspresi)\n")

    findings = CodeReviewerAgent()._static_review(_context(tmp_path))

    assert len(findings) == 1
    finding = findings[0]
    assert finding["title"] == "Eksekusi kode dinamis"
    assert finding["severity"] == "high"
    assert finding["file"] == "app.py"
    assert finding["line"] == 2


def test_eval_in_comments_strings_and_callbacks_is_ignored_but_real_calls_are_found(client, tmp_path):
    _write(
        tmp_path,
        "ui.js",
        "// contoh: eval(x)\nconst pesan = 'jangan pakai eval(y)';\nconst hasil = eval(inputUser);\nnew Function('return 1');\n",
    )

    findings = CodeReviewerAgent()._static_review(_context(tmp_path))

    assert [finding["line"] for finding in findings] == [3, 4]
    assert all(finding["file"] == "ui.js" for finding in findings)


def test_duplicate_findings_are_saved_as_one_row(client, tmp_path):
    """Dua temuan identik (judul + berkas + baris) tampil sebagai satu baris."""
    _write(tmp_path, "app.py", "hasil = eval(input_user)\n")
    duplicate = {
        "severity": "high",
        "file": "app.py",
        "line": 1,
        "title": "Eksekusi kode dinamis",
        "description": "Pola berisiko ditemukan pada baris 1.",
        "recommendation": "Hindari eval/exec pada input pengguna.",
    }
    providers = _FakeProvider([duplicate, dict(duplicate)])

    result = CodeReviewerAgent().run(_context(tmp_path, providers))

    saved = db.fetch_all("SELECT * FROM bugs WHERE project_id = ?", ("proj-scope",))
    assert len(saved) == 1
    assert result["blocking"] == 1
    assert len(result["findings"]) == 1


def test_findings_in_non_code_locations_are_never_blocking(client, tmp_path):
    """Temuan AI yang menunjuk dokumen diturunkan ke info agar tidak memblokir."""
    _write(tmp_path, "app.py", "print('halo')\n")
    _write(tmp_path, "docs/research.md", "# Riset\n")
    provider_findings = [
        {"severity": "high", "file": "docs/research.md", "line": 259, "title": "Eksekusi kode dinamis", "description": "dokumen", "recommendation": "-"},
        {"severity": "high", "file": "app.py", "line": 1, "title": "Masalah nyata", "description": "kode", "recommendation": "-"},
    ]

    result = CodeReviewerAgent().run(_context(tmp_path, _FakeProvider(provider_findings)))

    by_title = {item["title"]: item["severity"] for item in result["findings"]}
    assert by_title["Eksekusi kode dinamis"] == "info"
    assert by_title["Masalah nyata"] == "high"
    assert result["blocking"] == 1
    assert is_code_path("docs/research.md") is False


def test_debugging_marks_docs_finding_false_positive_and_does_not_fail(client, tmp_path):
    project_id = client.post("/api/projects", json={"instruction": "buatkan aplikasi kalkulator", "auto_start": False}).json()["id"]
    for _ in range(2):
        db.insert(
            "bugs",
            {
                "id": new_id("bug"),
                "project_id": project_id,
                "title": "Eksekusi kode dinamis",
                "description": "Pola berisiko ditemukan pada baris 259.",
                "severity": "high",
                "status": "open",
                "file_path": "docs/research.md",
                "line_number": 259,
                "created_at": now_iso(),
            },
        )
    events: list[tuple[str, str]] = []
    context = AgentContext(
        project={"id": project_id},
        task={"id": "task-debug", "agent": "debugging"},
        workdir=tmp_path,
        providers=ProviderManager(),
        emit=lambda type, message, **kwargs: events.append((type, message)) or 1,
    )

    result = DebuggingAgent().run(context)

    assert result["status"] == "no_blocking"
    assert result["patches"] == []
    assert "debugging_false_positives" in [type for type, _ in events]
    assert all(row["status"] == "false_positive" for row in db.fetch_all("SELECT status FROM bugs WHERE project_id = ?", (project_id,)))
    # false positive bukan kegagalan: pesan kegagalan 0 patch tidak muncul.
    assert "unresolved" not in result["status"]


def _seed_release_project(client, tmp_path: Path, bugs: list[dict]) -> str:
    project_id = client.post("/api/projects", json={"instruction": "buatkan aplikasi kalkulator", "auto_start": False}).json()["id"]
    db.update(
        "projects",
        {"spec_json": json_dumps({"acceptance_criteria": [{"id": "AC-1", "description": "Kalkulator menghitung"}]})},
        {"id": project_id},
    )
    for relative in ("README.md", "DEPLOYMENT.md", ".env.example"):
        _write(tmp_path, relative, "dokumentasi\n")
    for category in ("analysis-static", "ui-static"):
        db.insert(
            "test_runs",
            {
                "id": new_id("test"),
                "project_id": project_id,
                "task_id": "task-analysis",
                "command": json_dumps({"category": category}),
                "status": "passed",
                "exit_code": 0,
                "duration_ms": 5,
                "output": "ok",
                "created_at": now_iso(),
            },
        )
    db.insert(
        "tasks",
        {
            "id": new_id("task"),
            "project_id": project_id,
            "run_id": 1,
            "name": "review",
            "description": "review",
            "agent": "code_reviewer",
            "capability": "review",
            "status": "succeeded",
            "attempts": 1,
            "created_at": now_iso(),
        },
    )
    for bug in bugs:
        db.insert(
            "bugs",
            {
                "id": new_id("bug"),
                "project_id": project_id,
                "title": bug["title"],
                "description": bug.get("description", ""),
                "severity": bug["severity"],
                "status": bug.get("status", "open"),
                "file_path": bug.get("file_path"),
                "line_number": bug.get("line"),
                "created_at": now_iso(),
            },
        )
    return project_id


def _release_context(project_id: str, tmp_path: Path) -> AgentContext:
    return AgentContext(
        project={"id": project_id},
        task={"id": "task-release", "agent": "release_manager"},
        workdir=tmp_path,
        providers=ProviderManager(),
        emit=lambda *args, **kwargs: 0,
        specification={"acceptance_criteria": [{"id": "AC-1", "description": "Kalkulator menghitung"}]},
    )


def test_run_with_only_non_blocking_findings_is_ready_for_release(client, tmp_path):
    project_id = _seed_release_project(
        client,
        tmp_path,
        [
            {"title": "CSS tidak rapi", "severity": "medium", "file_path": "src/App.css"},
            {"title": "Catatan dokumen", "severity": "info", "file_path": "docs/research.md", "line": 259},
        ],
    )

    result = ReleaseManagerAgent().run(_release_context(project_id, tmp_path))

    assert result["ready"] is True
    assert result["quality_gate"]["status"] == "READY FOR RELEASE"
    assert result["quality_gate"]["open_blocking_bugs"] == 0
    assert any("non-blocking" in item for item in result["quality_gate"]["limitations"])


def test_non_code_blocking_finding_does_not_block_release(client, tmp_path):
    project_id = _seed_release_project(
        client,
        tmp_path,
        [{"title": "Eksekusi kode dinamis", "severity": "high", "file_path": "docs/research.md", "line": 259}],
    )

    result = ReleaseManagerAgent().run(_release_context(project_id, tmp_path))

    assert result["ready"] is True


def test_real_open_blocking_finding_still_blocks_release(client, tmp_path):
    project_id = _seed_release_project(
        client,
        tmp_path,
        [{"title": "Eksekusi kode dinamis", "severity": "high", "file_path": "app.py", "line": 2}],
    )

    result = ReleaseManagerAgent().run(_release_context(project_id, tmp_path))

    assert result["ready"] is False
    assert result["quality_gate"]["open_blocking_bugs"] == 1


def test_resolved_blocking_finding_does_not_block_release(client, tmp_path):
    project_id = _seed_release_project(
        client,
        tmp_path,
        [{"title": "Eksekusi kode dinamis", "severity": "high", "file_path": "app.py", "line": 2, "status": "resolved"}],
    )

    result = ReleaseManagerAgent().run(_release_context(project_id, tmp_path))

    assert result["ready"] is True


def test_repair_loop_skipped_when_nothing_blocking_remains(client, monkeypatch):
    """Tanpa temuan blocking nyata, jangan iterasi perbaikan dan jangan gagalkan run."""
    from aogx_build.orchestrator import orchestrator

    created = client.post("/api/projects", json={"instruction": "buatkan aplikasi kalkulator", "auto_start": False}).json()
    project_id, run_id = created["id"], created["run_id"]
    review_id = orchestrator._add_task(project_id, run_id, "review", "code_reviewer", "review", [], [])
    db.update("tasks", {"status": "failed", "error": "Review selesai: 2 temuan, 2 blocking."}, {"id": review_id})

    class NoBlockingDebug:
        def run(self, context):
            return {"status": "no_blocking", "patches": [], "diagnosis": "Semua temuan false positive."}

    monkeypatch.setitem(orchestrator.agents, "debugging", NoBlockingDebug())
    failed_review = dict(db.fetch_one("SELECT * FROM tasks WHERE id = ?", (review_id,)))

    orchestrator._repair_loop(project_id, run_id, [failed_review])

    project_status = db.fetch_one("SELECT status FROM projects WHERE id = ?", (project_id,))["status"]
    assert project_status not in {"needs_attention", "failed"}  # run tidak dihentikan sebagai gagal
    assert db.fetch_one("SELECT status FROM tasks WHERE id = ?", (review_id,))["status"] == "succeeded"


def test_deep_ai_analysis_downgrades_doc_findings_to_info(client, tmp_path):
    """Analisis AI mendalam juga tidak boleh menjadikan dokumen sebagai blocking."""
    from aogx_build.agents.testing import TestingEngineerAgent

    project_id = client.post("/api/projects", json={"instruction": "buatkan aplikasi kalkulator", "auto_start": False}).json()["id"]
    _write(tmp_path, "app.py", "print('ok')\n")
    _write(tmp_path, "docs/research.md", "# Riset menyebut eval()\n")
    providers = _FakeProvider(
        [
            {"severity": "high", "file": "docs/research.md", "line": 1, "title": "Eksekusi kode dinamis", "description": "dokumen", "recommendation": "-"},
            {"severity": "high", "file": "docs/research.md", "line": 1, "title": "Eksekusi kode dinamis", "description": "kembar", "recommendation": "-"},
        ]
    )
    context = AgentContext(
        project={"id": project_id},
        task={"id": "task-testing", "agent": "testing_engineer"},
        workdir=tmp_path,
        providers=providers,
        emit=lambda *args, **kwargs: 0,
        specification={},
    )

    record, status, provider, model = TestingEngineerAgent()._ai_deep_analysis(context)

    assert record["status"] == "passed"
    assert status.startswith("completed:")
    rows = db.fetch_all("SELECT severity, title FROM bugs WHERE project_id = ?", (project_id,))
    assert len(rows) == 1  # kembar digabung
    assert rows[0]["severity"] == "info"
