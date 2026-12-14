"""Tes quality gate: tidak ada kegagalan AI yang digandakan atau menghantui.

Fokus:
- Record `analysis-ai` tidak pernah diubah menjadi bug duplikat (temuannya
  sudah disimpan sebagai bug tersendiri).
- Kegagalan provider/output AI apa pun tercatat sebagai "skipped" yang jujur,
  bukan crash atau temuan palsu.
- Quality gate memakai record terbaru per pemeriksaan sehingga analisis yang
  sudah diperbaiki tidak dihantui kegagalan iterasi lama, tetapi kegagalan
  terbaru tetap menggagalkan rilis.
"""

from __future__ import annotations

import json
from pathlib import Path

from aogx_build.agents.base import AgentContext
from aogx_build.agents.release import ReleaseManagerAgent, _latest_records
from aogx_build.agents.testing import TestingEngineerAgent
from aogx_build.db import db
from aogx_build.providers.base import ChatResponse
from aogx_build.utils import new_id, now_iso


class StubProviders:
    """Provider tiruan: route review selalu ada, respons bisa diatur per tes."""

    def __init__(self, response: ChatResponse | None = None, error: Exception | None = None):
        self.response = response
        self.error = error

    def has_route(self, capability: str) -> bool:
        return True

    def complete(self, capability, messages, **kwargs):  # noqa: ANN001
        if self.error is not None:
            raise self.error
        return self.response


def make_context(tmp_path: Path, providers: StubProviders) -> AgentContext:
    (tmp_path / "index.html").write_text(
        '<!doctype html><html><head><meta name="viewport" content="width=device-width"></head>'
        "<body><main>ok</main></body></html>",
        encoding="utf-8",
    )
    (tmp_path / "styles.css").write_text("@media(max-width:600px){body{}}\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    return AgentContext(
        project={"id": new_id("proj"), "target": "static-web", "iteration": 0},
        task={"id": new_id("task"), "agent": "testing"},
        workdir=tmp_path,
        providers=providers,
        emit=lambda *args, **kwargs: 0,
        specification={"features": [], "acceptance_criteria": [{"id": "AC-1", "description": "ok"}]},
    )


def analysis_findings(*, blocking: bool = True) -> ChatResponse:
    severity = "high" if blocking else "low"
    return ChatResponse(
        text=json.dumps(
            {
                "findings": [
                    {
                        "severity": severity,
                        "file": "app.py",
                        "line": 1,
                        "title": "Contoh temuan dari analisis AI",
                        "description": "Skenario gagal konkret untuk pengujian.",
                        "recommendation": "Perbaiki demikian.",
                    }
                ]
            }
        ),
        provider="gemini",
        model="gemini-test",
    )


def bug_rows(project_id: str) -> list[dict]:
    return [dict(row) for row in db.fetch_all("SELECT * FROM bugs WHERE project_id = ?", (project_id,))]


def recorded_runs(project_id: str) -> list[dict]:
    return [dict(row) for row in db.fetch_all("SELECT * FROM test_runs WHERE project_id = ?", (project_id,))]


def test_analysis_ai_findings_become_bugs_without_duplicate(tmp_path):
    """Temuan analisis AI menjadi bug tersendiri; record analysis-ai tidak
    diubah jadi bug "analysis-ai failed" yang menduplikasi hitungan."""
    context = make_context(tmp_path, StubProviders(response=analysis_findings(blocking=True)))
    TestingEngineerAgent().run(context)

    bugs = bug_rows(context.project_id)
    titles = [bug["title"] for bug in bugs]
    assert titles == ["Contoh temuan dari analisis AI"]
    assert bugs[0]["severity"] == "high"
    assert "Skenario gagal konkret" in bugs[0]["description"]

    records = recorded_runs(context.project_id)
    ai_records = [
        row for row in records if json.loads(row["command"]).get("category") == "analysis-ai"
    ]
    assert len(ai_records) == 1
    # Record tetap "failed" agar loop perbaikan berjalan — tapi bukan bug.
    assert ai_records[0]["status"] == "failed"


def test_analysis_ai_failure_is_skipped_not_a_fake_bug(tmp_path):
    """Provider AI yang error (atau output rusak) tidak menjatuhkan analisis:
    tercatat sebagai skipped dan tidak menghasilkan bug karangan."""
    context = make_context(tmp_path, StubProviders(error=RuntimeError("provider down")))
    result = TestingEngineerAgent().run(context)

    assert not bug_rows(context.project_id)
    ai_records = [
        row for row in recorded_runs(context.project_id) if json.loads(row["command"]).get("category") == "analysis-ai"
    ]
    assert len(ai_records) == 1
    assert ai_records[0]["status"] == "skipped"
    assert result["status"] == "passed"  # pemeriksaan statis tetap jadi bukti


def test_analysis_ai_unparseable_output_is_skipped(tmp_path):
    """Output model yang bukan JSON tetap tidak menghasilkan bug palsu."""
    response = ChatResponse(text="maaf, saya tidak bisa memformat JSON", provider="gemini", model="gemini-test")
    context = make_context(tmp_path, StubProviders(response=response))
    TestingEngineerAgent().run(context)

    assert not bug_rows(context.project_id)
    ai_records = [
        row for row in recorded_runs(context.project_id) if json.loads(row["command"]).get("category") == "analysis-ai"
    ]
    assert ai_records and ai_records[0]["status"] == "skipped"


def test_latest_records_keeps_only_newest_per_check():
    old = {"command": '{"category": "analysis-ai", "command": ["analyze"]}', "status": "failed", "created_at": "2026-01-01T00:00:00Z"}
    new = {"command": '{"category": "analysis-ai", "command": ["analyze"]}', "status": "passed", "created_at": "2026-01-02T00:00:00Z"}
    other = {"command": '{"category": "ui-static", "command": ["inspect"]}', "status": "passed", "created_at": "2026-01-01T00:00:00Z"}
    latest = _latest_records([new, old, other])
    statuses = {(json.loads(row["command"])["category"], row["status"]) for row in latest}
    assert statuses == {("analysis-ai", "passed"), ("ui-static", "passed")}


def _insert_test_run(project_id: str, category: str, command: list[str], status: str, created_at: str) -> None:
    db.insert(
        "test_runs",
        {
            "id": new_id("test"),
            "project_id": project_id,
            "task_id": None,
            "iteration": 0,
            "command": json.dumps({"category": category, "command": command, "backend": "static-analysis"}),
            "status": status,
            "exit_code": 0 if status == "passed" else 1,
            "output": "evidence",
            "duration_ms": 0,
            "created_at": created_at,
        },
    )


def _release_context(tmp_path: Path, project_id: str) -> AgentContext:
    for name in ("README.md", "DEPLOYMENT.md", ".env.example"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    db.insert(
        "tasks",
        {
            "id": new_id("task"),
            "project_id": project_id,
            "run_id": 0,
            "name": "Independent code review",
            "description": "review",
            "agent": "code_reviewer",
            "status": "succeeded",
            "created_at": now_iso(),
        },
    )
    return AgentContext(
        project={"id": project_id, "target": "static-web", "iteration": 0},
        task={"id": new_id("task"), "agent": "release_manager"},
        workdir=tmp_path,
        providers=StubProviders(),
        emit=lambda *args, **kwargs: 0,
        specification={"assumptions": [], "acceptance_criteria": [{"id": "AC-1", "description": "ok"}]},
    )


def test_release_gate_passes_when_latest_analysis_is_clean(tmp_path):
    """Analisis yang diperbaiki lalu lulus tidak dihantui kegagalan iterasi lama."""
    project_id = new_id("proj")
    context = _release_context(tmp_path, project_id)
    _insert_test_run(project_id, "analysis-static", ["check", "static"], "passed", "2026-01-01T00:00:00Z")
    _insert_test_run(project_id, "ui-static", ["inspect", "viewport"], "passed", "2026-01-01T00:00:00Z")
    # Iterasi lama gagal, percobaan terbaru untuk pemeriksaan yang sama lulus.
    _insert_test_run(project_id, "analysis-ai", ["analyze", "ai-deep-review"], "failed", "2026-01-01T00:00:00Z")
    _insert_test_run(project_id, "analysis-ai", ["analyze", "ai-deep-review"], "passed", "2026-01-02T00:00:00Z")

    result = ReleaseManagerAgent().run(context)
    checks = result["quality_gate"]["checks"]
    assert checks["no_failed_analyses"] is True
    assert checks["deep_ai_analysis"] is True
    assert result["ready"] is True


def test_release_gate_still_blocks_on_current_failures(tmp_path):
    """Kegagalan terbaru tetap jujur menggagalkan quality gate."""
    project_id = new_id("proj")
    context = _release_context(tmp_path, project_id)
    _insert_test_run(project_id, "analysis-static", ["check", "static"], "passed", "2026-01-01T00:00:00Z")
    _insert_test_run(project_id, "ui-static", ["inspect", "viewport"], "passed", "2026-01-01T00:00:00Z")
    _insert_test_run(project_id, "analysis-ai", ["analyze", "ai-deep-review"], "passed", "2026-01-01T00:00:00Z")
    _insert_test_run(project_id, "analysis-ai", ["analyze", "ai-deep-review"], "failed", "2026-01-02T00:00:00Z")

    result = ReleaseManagerAgent().run(context)
    checks = result["quality_gate"]["checks"]
    assert checks["no_failed_analyses"] is False
    assert result["ready"] is False
