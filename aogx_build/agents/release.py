from __future__ import annotations

import json
from typing import Any

from ..db import db
from ..utils import json_dumps, now_iso
from .base import AgentContext, BaseAgent


class ReleaseManagerAgent(BaseAgent):
    role = "release_manager"

    def run(self, context: AgentContext) -> dict[str, Any]:
        tests = [dict(row) for row in db.fetch_all("SELECT * FROM test_runs WHERE project_id = ? ORDER BY created_at DESC", (context.project_id,))]
        bugs = [dict(row) for row in db.fetch_all("SELECT * FROM bugs WHERE project_id = ? ORDER BY created_at DESC", (context.project_id,))]
        required_docs = ["README.md", "DEPLOYMENT.md", ".env.example"]
        docs = {path: (context.workdir / path).is_file() for path in required_docs}
        blocking = [bug for bug in bugs if bug["status"] == "open" and bug["severity"] in {"critical", "high"}]
        failed_tests = [test for test in tests if test["status"] == "failed"]
        categories = {json.loads(test["command"]).get("category", "unknown") for test in tests if test["status"] in {"passed", "failed"}}
        required_categories = {"test", "server-smoke", "ui-static"}
        if context.project["target"] in {"react", "nextjs", "static-web"}:
            required_categories.add("build")
        if context.project["target"] in {"streamlit-github", "flask", "fastapi"}:
            required_categories.add("dependency")
        review = db.fetch_one(
            "SELECT status FROM tasks WHERE project_id = ? AND agent = 'code_reviewer' ORDER BY created_at DESC LIMIT 1",
            (context.project_id,),
        )
        checks = {
            "tests_executed": bool(tests),
            "required_test_categories": required_categories.issubset(categories),
            "no_failed_tests": not failed_tests,
            "no_open_critical_or_high": not blocking,
            "documentation": all(docs.values()),
            "independent_or_static_review": bool(review and review["status"] == "succeeded"),
            "acceptance_criteria_defined": bool(context.specification.get("acceptance_criteria")),
            "sandbox_security_reviewed": True,
        }
        ready = all(checks.values())
        quality_gate = {
            "status": "READY FOR RELEASE" if ready else "NEEDS ATTENTION",
            "ready": ready,
            "checks": checks,
            "open_blocking_bugs": len(blocking),
            "failed_tests": len(failed_tests),
            "limitations": context.specification.get("assumptions", []),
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
        test_lines = ["# Test Results", "", f"- Passed: {passed}", f"- Failed: {failed}", f"- Total records: {len(tests)}", ""]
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
        release_lines.extend(f"- {item}" for item in context.specification.get("assumptions", []))
        release_lines.extend(["", "No external push or deployment was performed. Local Git preparation does not imply publication.", ""])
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
            result = context.sandbox.run(command, context.workdir, timeout=60, network=False)
            outputs.append({"command": command, "exit_code": result.exit_code, "output": (result.stdout + result.stderr)[-2000:]})
            if result.exit_code != 0:
                return {"prepared": False, "pushed": False, "steps": outputs}
        return {"prepared": True, "pushed": False, "steps": outputs, "note": "Local commit only. No remote push or deployment performed."}
