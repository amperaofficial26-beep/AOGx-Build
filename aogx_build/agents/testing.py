from __future__ import annotations

import json
import re
from typing import Any

import httpx

from ..db import db
from ..targets import get_target
from ..utils import new_id, now_iso, truncate
from .base import AgentContext, BaseAgent


class TestingEngineerAgent(BaseAgent):
    role = "testing_engineer"

    def run(self, context: AgentContext) -> dict[str, Any]:
        adapter = get_target(context.project["target"])
        results: list[dict[str, Any]] = []
        for command in adapter.install_commands:
            context.event("dependency_install_started", f"Memasang dependensi: {' '.join(command)}")
            result = context.sandbox.run(command, context.workdir, timeout=600, network=True, memory_mb=1536)
            record = self._record(context, command, result, category="dependency")
            results.append(record)
            context.event("dependency_install_finished", f"Instalasi dependensi selesai dengan exit code {result.exit_code}.", level="info" if result.success else "error", data={"exit_code": result.exit_code})
            if not result.success:
                break
        if all(item["status"] == "passed" for item in results):
            for command in adapter.test_commands:
                context.event("test_started", f"Menjalankan test: {' '.join(command)}")
                result = context.sandbox.run(command, context.workdir, timeout=300, network=False)
                record = self._record(context, command, result, category="test")
                results.append(record)
                context.event("test_finished", f"Test selesai dengan exit code {result.exit_code}.", level="info" if result.success else "error", data={"exit_code": result.exit_code, "duration_ms": result.duration_ms})
            for command in adapter.build_commands:
                context.event("build_started", f"Build verification: {' '.join(command)}")
                result = context.sandbox.run(command, context.workdir, timeout=300, network=False)
                record = self._record(context, command, result, category="build")
                results.append(record)
                context.event("build_finished", f"Build selesai dengan exit code {result.exit_code}.", level="info" if result.success else "error", data={"exit_code": result.exit_code})
        ui_result = self._ui_static_check(context)
        results.append(ui_result)
        results.extend(self._feature_static_checks(context))
        if all(item["status"] == "passed" for item in results):
            smoke = self._server_smoke(context, adapter)
            results.append(smoke)
        else:
            context.event("server_smoke_skipped", "Smoke test server dilewati karena tahap sebelumnya gagal.", level="warning")
        failures = [item for item in results if item["status"] == "failed"]
        for failure in failures:
            self._create_bug(context, failure)
        status = "failed" if failures else "passed"
        summary = {
            "total": len([item for item in results if item["status"] != "skipped"]),
            "passed": len([item for item in results if item["status"] == "passed"]),
            "failed": len(failures),
            "skipped": len([item for item in results if item["status"] == "skipped"]),
        }
        context.event("testing_completed", f"Testing selesai: {summary['passed']} lulus, {summary['failed']} gagal, {summary['skipped']} dilewati.", level="error" if failures else "info", data=summary)
        return {"status": status, "summary": summary, "results": results}

    def _record(self, context: AgentContext, command: list[str], result: Any, category: str) -> dict[str, Any]:
        test_id = new_id("test")
        status = "passed" if result.success else "failed"
        output = f"$ {' '.join(command)}\n\nSTDOUT:\n{result.stdout}\n\nSTDERR:\n{result.stderr}"
        db.insert(
            "test_runs",
            {
                "id": test_id,
                "project_id": context.project_id,
                "task_id": context.task_id,
                "iteration": context.project.get("iteration", 0),
                "command": json.dumps({"category": category, "command": command, "backend": result.backend}),
                "status": status,
                "exit_code": result.exit_code,
                "output": truncate(output, 100000),
                "duration_ms": result.duration_ms,
                "created_at": now_iso(),
            },
        )
        return {"id": test_id, "category": category, "command": command, "status": status, "exit_code": result.exit_code, "duration_ms": result.duration_ms, "output": truncate(output, 12000)}

    def _ui_static_check(self, context: AgentContext) -> dict[str, Any]:
        target = context.project["target"]
        if target == "streamlit-github":
            app_source = (context.workdir / "app.py").read_text(encoding="utf-8", errors="ignore") if (context.workdir / "app.py").exists() else ""
            has_layout = "st.set_page_config" in app_source and "layout=" in app_source
            has_columns = "st.columns" in app_source
            passed = has_layout and has_columns
            test_id = new_id("test")
            output = f"Streamlit page config: {has_layout}\nResponsive columns: {has_columns}\nNote: static inspection, not a visual browser test."
            db.insert(
                "test_runs",
                {
                    "id": test_id,
                    "project_id": context.project_id,
                    "task_id": context.task_id,
                    "iteration": context.project.get("iteration", 0),
                    "command": json.dumps({"category": "ui-static", "command": ["inspect", "streamlit-layout"]}),
                    "status": "passed" if passed else "failed",
                    "exit_code": 0 if passed else 1,
                    "output": output,
                    "duration_ms": 0,
                    "created_at": now_iso(),
                },
            )
            return {"id": test_id, "category": "ui-static", "command": ["inspect", "streamlit-layout"], "status": "passed" if passed else "failed", "exit_code": 0 if passed else 1, "duration_ms": 0, "output": output}
        if target in {"fastapi", "flask"}:
            html_files = list((context.workdir / "templates").glob("*.html")) + list((context.workdir / "static").glob("*.html"))
        else:
            html_files = list(context.workdir.glob("*.html"))
        css_files = list(context.workdir.rglob("*.css"))
        has_viewport = any('name="viewport"' in path.read_text(encoding="utf-8", errors="ignore") for path in html_files)
        if target == "nextjs":
            layout = context.workdir / "app" / "layout.js"
            has_viewport = layout.exists() and "viewport" in layout.read_text(encoding="utf-8", errors="ignore") and "device-width" in layout.read_text(encoding="utf-8", errors="ignore")
        has_responsive = any("@media" in path.read_text(encoding="utf-8", errors="ignore") for path in css_files)
        passed = has_viewport and has_responsive
        test_id = new_id("test")
        output = f"HTML files: {len(html_files)}\nViewport meta: {has_viewport}\nResponsive CSS media queries: {has_responsive}\nNote: static inspection, not a visual browser test."
        db.insert(
            "test_runs",
            {
                "id": test_id,
                "project_id": context.project_id,
                "task_id": context.task_id,
                "iteration": context.project.get("iteration", 0),
                "command": json.dumps({"category": "ui-static", "command": ["inspect", "viewport", "responsive-css"]}),
                "status": "passed" if passed else "failed",
                "exit_code": 0 if passed else 1,
                "output": output,
                "duration_ms": 0,
                "created_at": now_iso(),
            },
        )
        return {"id": test_id, "category": "ui-static", "command": ["inspect", "viewport", "responsive-css"], "status": "passed" if passed else "failed", "exit_code": 0 if passed else 1, "duration_ms": 0, "output": output}

    def _feature_static_checks(self, context: AgentContext) -> list[dict[str, Any]]:
        source_parts = []
        for path in context.workdir.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css"}:
                continue
            if any(part in {".git", "node_modules", ".venv", ".aogi_deps", "__pycache__", ".next", "dist"} for part in path.parts):
                continue
            if path.stat().st_size <= 300000:
                source_parts.append(path.read_text(encoding="utf-8", errors="ignore"))
        source = "\n".join(source_parts).lower()
        markers = {
            "dashboard": ["dashboard", "stats", "ringkasan"],
            "pemasukan": ["income", "pemasukan"],
            "pengeluaran": ["expense", "pengeluaran"],
            "kategori": ["category", "kategori"],
            "riwayat": ["history", "transaction", "riwayat"],
            "statistik": ["chart", "stat", "grafik"],
            "penyimpanan": ["localstorage", "sqlite", "storage", "database"],
            "responsif": ["@media", "responsive", "st.columns", "layout='wide'"],
            "autentikasi": ["login", "auth", "password"],
        }
        records = []
        for feature in context.specification.get("features", []):
            feature_lower = str(feature).lower()
            candidates = next((values for key, values in markers.items() if key in feature_lower), None)
            if candidates:
                passed = any(marker in source for marker in candidates)
            else:
                tokens = [token for token in re.findall(r"[a-zA-Z]{4,}", feature_lower) if token not in {"dengan", "dan", "yang", "untuk", "data", "fitur"}]
                passed = any(token in source for token in tokens) if tokens else True
            test_id = new_id("test")
            output = f"Feature: {feature}\nStatic implementation markers found: {passed}\nNote: static evidence; functional behavior is covered by generated tests where available."
            db.insert(
                "test_runs",
                {
                    "id": test_id,
                    "project_id": context.project_id,
                    "task_id": context.task_id,
                    "iteration": context.project.get("iteration", 0),
                    "command": json.dumps({"category": "feature-static", "feature": feature}),
                    "status": "passed" if passed else "failed",
                    "exit_code": 0 if passed else 1,
                    "output": output,
                    "duration_ms": 0,
                    "created_at": now_iso(),
                },
            )
            records.append({"id": test_id, "category": "feature-static", "feature": feature, "command": ["inspect", "feature", feature], "status": "passed" if passed else "failed", "exit_code": 0 if passed else 1, "duration_ms": 0, "output": output})
        return records

    def _server_smoke(self, context: AgentContext, adapter: Any) -> dict[str, Any]:
        command = list(adapter.run_command)
        test_id = new_id("test")
        try:
            context.event("server_start", "Menjalankan aplikasi pada port terisolasi.")
            server = context.sandbox.start_server(context.project_id, context.workdir, command)
            response = httpx.get(server["url"] + "/", timeout=10)
            body = response.text
            passed = response.status_code < 500 and len(body.strip()) > 20
            output = f"GET / -> {response.status_code}\nContent-Type: {response.headers.get('content-type')}\nBytes: {len(body)}\nBackend: {context.sandbox.backend}\nServer log: {server['log_path']}"
            if adapter.id in {"flask", "fastapi"}:
                health = httpx.get(server["url"] + "/api/health", timeout=10)
                passed = passed and health.status_code == 200
                output += f"\nGET /api/health -> {health.status_code}"
            status = "passed" if passed else "failed"
            exit_code = 0 if passed else 1
        except Exception as exc:  # noqa: BLE001 - convert startup failures into test evidence
            output = f"Server smoke failed: {type(exc).__name__}: {exc}"
            status = "failed"
            exit_code = 1
        finally:
            context.sandbox.stop_server(context.project_id)
        db.insert(
            "test_runs",
            {
                "id": test_id,
                "project_id": context.project_id,
                "task_id": context.task_id,
                "iteration": context.project.get("iteration", 0),
                "command": json.dumps({"category": "server-smoke", "command": command}),
                "status": status,
                "exit_code": exit_code,
                "output": truncate(output, 20000),
                "duration_ms": 0,
                "created_at": now_iso(),
            },
        )
        context.event("server_smoke_finished", output, level="info" if status == "passed" else "error")
        return {"id": test_id, "category": "server-smoke", "command": command, "status": status, "exit_code": exit_code, "duration_ms": 0, "output": output}

    @staticmethod
    def _create_bug(context: AgentContext, failure: dict[str, Any]) -> None:
        title = f"{failure['category']} failed: {' '.join(failure['command'])}"
        db.insert(
            "bugs",
            {
                "id": new_id("bug"),
                "project_id": context.project_id,
                "test_run_id": failure["id"],
                "task_id": context.task_id,
                "title": title[:300],
                "description": failure.get("output", "")[:12000],
                "severity": "high",
                "status": "open",
                "created_at": now_iso(),
            },
        )
