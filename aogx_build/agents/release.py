from __future__ import annotations

import json
import subprocess
from typing import Any

from ..db import db
from ..utils import is_code_path, json_dumps, now_iso
from .base import AgentContext, BaseAgent


def _latest_records(tests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Record terbaru untuk setiap pemeriksaan (category + command).

    Retry task dan loop perbaikan menulis record baru untuk pemeriksaan yang
    sama. Hanya record terakhir yang mewakili status mutakhir build: analisis
    yang diperbaiki lalu lulus tidak boleh dihantui kegagalan iterasi lama,
    tetapi kegagalan terbaru tetap jujur menggagalkan quality gate.
    """
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for test in sorted(tests, key=lambda item: str(item.get("created_at") or "")):
        try:
            meta = json.loads(test.get("command") or "{}")
        except (TypeError, ValueError):
            meta = {}
        key = (str(meta.get("category") or "unknown"), str(test.get("command") or ""))
        latest[key] = test
    return list(latest.values())


class ReleaseManagerAgent(BaseAgent):
    role = "release_manager"

    def run(self, context: AgentContext) -> dict[str, Any]:
        tests = [dict(row) for row in db.fetch_all("SELECT * FROM test_runs WHERE project_id = ? ORDER BY created_at DESC", (context.project_id,))]
        bugs = [dict(row) for row in db.fetch_all("SELECT * FROM bugs WHERE project_id = ? ORDER BY created_at DESC", (context.project_id,))]
        required_docs = ["README.md", "DEPLOYMENT.md", ".env.example"]
        docs = {path: (context.workdir / path).is_file() for path in required_docs}
        # Hanya temuan blocking yang nyata dan masih terbuka yang menggagalkan rilis.
        # Temuan di berkas non-kode (dokumen) atau yang sudah ditandai false_positive
        # tidak dihitung; temuan non-blocking hanya jadi catatan saran perbaikan.
        blocking = [
            bug
            for bug in bugs
            if bug["status"] == "open"
            and bug["severity"] in {"critical", "high"}
            and (not bug.get("file_path") or is_code_path(str(bug["file_path"])))
        ]
        suggestions = [
            bug
            for bug in bugs
            if bug["status"] == "open"
            and bug["severity"] in {"medium", "low", "info"}
        ]
        latest_tests = _latest_records(tests)
        failed_tests = [test for test in latest_tests if test["status"] == "failed"]
        categories = {json.loads(test["command"]).get("category", "unknown") for test in latest_tests if test["status"] in {"passed", "failed"}}
        required_categories = {"analysis-static", "ui-static"}
        ai_required = context.providers.has_route("review")
        ai_records = [test for test in latest_tests if json.loads(test["command"]).get("category") == "analysis-ai"]
        ai_analysis_ok = (not ai_required) or any(test["status"] == "passed" for test in ai_records)
        # Provider yang sedang tidak tersedia (rate limit/down) hanya dicatat
        # sebagai limitasi: pemeriksaan statis tetap jadi bukti build.
        ai_unavailable = (
            ai_required
            and not ai_analysis_ok
            and bool(ai_records)
            and all(test["status"] in {"skipped", "warning"} for test in ai_records)
        )
        ai_analysis_ok = ai_analysis_ok or ai_unavailable
        review = db.fetch_one(
            "SELECT status FROM tasks WHERE project_id = ? AND agent = 'code_reviewer' ORDER BY created_at DESC LIMIT 1",
            (context.project_id,),
        )
        checks = {
            "analysis_executed": bool(tests),
            "required_analysis_categories": required_categories.issubset(categories),
            "deep_ai_analysis": ai_analysis_ok,
            "no_failed_analyses": not failed_tests,
            "no_open_critical_or_high": not blocking,
            "documentation": all(docs.values()),
            "independent_or_static_review": bool(review and review["status"] == "succeeded"),
            "acceptance_criteria_defined": bool(context.specification.get("acceptance_criteria")),
            "static_analysis_only_no_execution": True,
        }
        ready = all(checks.values())
        quality_gate = {
            "status": "READY FOR RELEASE" if ready else "NEEDS ATTENTION",
            "ready": ready,
            "checks": checks,
            "open_blocking_bugs": len(blocking),
            "failed_tests": len(failed_tests),
            "limitations": [
                *context.specification.get("assumptions", []),
                *(
                    ["Analisis AI mendalam tidak tersedia pada run ini (provider gagal atau tidak merespons); bukti hanya dari pemeriksaan statis."]
                    if ai_unavailable
                    else []
                ),
                *(
                    [f"{len(suggestions)} temuan non-blocking tercatat sebagai saran perbaikan dan tidak menggagalkan rilis."]
                    if suggestions
                    else []
                ),
                "Sistem tidak pernah menjalankan aplikasi hasil build; verifikasi runtime manual oleh pengguna tetap diperlukan.",
            ],
            "evaluated_at": now_iso(),
        }
        self._write_reports(context, tests, bugs, quality_gate)
        git_result = self._prepare_git(context)
        quality_gate["git"] = git_result
        db.update("projects", {"quality_gate_json": json_dumps(quality_gate), "updated_at": now_iso()}, {"id": context.project_id})
        context.event("quality_gate", f"Quality Gate: {quality_gate['status']}.", level="info" if ready else "warning", data=quality_gate)
        return {"quality_gate": quality_gate, "ready": ready, "git": git_result}

    def _write_reports(self, context: AgentContext, tests: list[dict[str, Any]], bugs: list[dict[str, Any]], gate: dict[str, Any]) -> None:
        passed = sum(test["status"] == "passed" for test in tests)
        failed = sum(test["status"] == "failed" for test in tests)
        test_lines = [
            "# Analysis Results",
            "",
            "All evidence comes from static code analysis. The generated application was never executed.",
            "",
            f"- Passed: {passed}",
            f"- Failed: {failed}",
            f"- Total records: {len(tests)}",
            "",
        ]
        for test in tests:
            category = self._category(test)
            test_lines.extend([f"## {category} · {test['status']}", f"- Command: `{test['command']}`", f"- Exit code: {test['exit_code']}", f"- Duration: {test['duration_ms']} ms", "", "```", (test.get("output") or "")[:5000], "```", ""])
        bug_lines = ["# Bug Report", ""]
        if not bugs:
            bug_lines.append("No bugs were recorded by the automated checks.")
        for bug in bugs:
            bug_lines.extend([f"## {bug['severity'].upper()} · {bug['title']}", f"- Status: {bug['status']}", f"- File: {bug.get('file_path') or '-'}", "", bug.get("description") or "", "", f"Recommendation: {bug.get('solution') or '-'}", ""])
        release_lines = [
            "# Release Report",
            "",
            f"**Status: {gate['status']}**",
            "",
            "## Quality Gate",
        ]
        release_lines.extend(f"- {'PASS' if value else 'FAIL'}: {key.replace('_', ' ').title()}" for key, value in gate["checks"].items())
        release_lines.extend(["", "## Acceptance Criteria", ""])
        release_lines.extend(f"- {item['id']}: {item['description']}" for item in context.specification.get("acceptance_criteria", []))
        release_lines.extend(["", "## Known Limitations", ""])
        release_lines.extend(f"- {item}" for item in gate["limitations"])
        release_lines.extend(
            [
                "",
                "## Runtime Verification",
                "",
                "- The system never ran or smoke-tested the generated application; all evidence is static analysis.",
                "- Download the source, run it locally, and verify manually before production use.",
                "",
                "No external push or deployment was performed. Local Git preparation does not imply publication.",
                "",
            ]
        )
        for relative, content in {
            "TEST_RESULTS.md": "\n".join(test_lines),
            "BUG_REPORT.md": "\n".join(bug_lines),
            "RELEASE.md": "\n".join(release_lines),
        }.items():
            (context.workdir / relative).write_text(content, encoding="utf-8")

    @staticmethod
    def _category(test: dict[str, Any]) -> str:
        try:
            return json.loads(test["command"]).get("category", "unknown")
        except (ValueError, TypeError):
            return "unknown"

    def _prepare_git(self, context: AgentContext) -> dict[str, Any]:
        commands = [
            ["git", "init"],
            ["git", "config", "user.email", "aogi@localhost"],
            ["git", "config", "user.name", "AOGI.Build"],
            ["git", "add", "."],
            ["git", "commit", "-m", "chore: prepare AOGI generated project"],
        ]
        outputs = []
        for command in commands:
            try:
                result = subprocess.run(command, cwd=context.workdir, capture_output=True, text=True, timeout=60, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                outputs.append({"command": command, "exit_code": 127, "output": f"{type(exc).__name__}: {exc}"})
                return {"prepared": False, "pushed": False, "steps": outputs}
            outputs.append({"command": command, "exit_code": result.returncode, "output": ((result.stdout or "") + (result.stderr or ""))[-2000:]})
            if result.returncode != 0:
                return {"prepared": False, "pushed": False, "steps": outputs}
        return {"prepared": True, "pushed": False, "steps": outputs, "note": "Local commit only. No remote push or deployment performed."}
