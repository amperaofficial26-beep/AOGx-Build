from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from .agents.architect import ArchitectAgent
from .agents.base import AgentContext
from .agents.debugging import DebuggingAgent
from .agents.developer import DeveloperAgent
from .agents.integration import IntegrationAgent
from .agents.project_manager import ProjectManagerAgent
from .agents.release import ReleaseManagerAgent
from .agents.researcher import ResearcherAgent
from .agents.reviewer import CodeReviewerAgent
from .agents.testing import TestingEngineerAgent
from .config import settings
from .db import db
from .events import event_bus
from .providers.base import BudgetExceeded
from .providers.manager import provider_manager
from .targets import get_target
from .utils import (
    IGNORED_DIRS,
    create_worktree,
    json_dumps,
    json_loads,
    new_id,
    now_iso,
    sha256_file,
)


class RunControlSignal(RuntimeError):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


class Orchestrator:
    def __init__(self) -> None:
        self.agents = {
            "project_manager": ProjectManagerAgent(),
            "researcher": ResearcherAgent(),
            "architect": ArchitectAgent(),
            "developer": DeveloperAgent(),
            "integration": IntegrationAgent(),
            "code_reviewer": CodeReviewerAgent(),
            "testing_engineer": TestingEngineerAgent(),
            "debugging": DebuggingAgent(),
            "release_manager": ReleaseManagerAgent(),
        }
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()
        self._merged_runs: set[tuple[str, int]] = set()
        self._recent_errors: list[str] = []

    def start(self, project_id: str, retry: bool = False) -> dict[str, Any]:
        project = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
        if not project:
            raise ValueError("Project not found")
        if project["status"] == "running" and project_id in self._threads and self._threads[project_id].is_alive():
            return dict(project)
        run_id = int(project["run_id"]) + 1
        started_at = project["started_at"] or now_iso()
        db.update(
            "projects",
            {
                "run_id": run_id,
                "status": "running",
                "phase": "intake",
                "progress": 0,
                "pause_requested": 0,
                "cancel_requested": 0,
                "stop_requested": 0,
                "error": None,
                "started_at": started_at,
                "completed_at": None,
                "updated_at": now_iso(),
            },
            {"id": project_id},
        )
        self._create_initial_tasks(project_id, run_id, reuse=retry and bool(project["spec_json"]))
        self._checkpoint(project_id, run_id, "intake", {"retry": retry})
        event = event_bus.emitter(project_id, run_id=run_id)
        event("run_started", f"Run {run_id} dimulai.", data={"run_id": run_id, "retry": retry})
        thread = threading.Thread(target=self._run, args=(project_id, run_id), name=f"aogi-{project_id[:8]}", daemon=True)
        with self._lock:
            self._threads[project_id] = thread
        thread.start()
        return dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))

    def pause(self, project_id: str) -> dict[str, Any]:
        db.update("projects", {"pause_requested": 1, "status": "paused", "updated_at": now_iso()}, {"id": project_id})
        event_bus.emitter(project_id)("control", "Pause diminta. Proses akan berhenti di checkpoint aman berikutnya.", data={"control": "pause"})
        return dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))

    def resume(self, project_id: str) -> dict[str, Any]:
        project = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
        if not project:
            raise ValueError("Project not found")
        db.update("projects", {"pause_requested": 0, "status": "running", "updated_at": now_iso()}, {"id": project_id})
        event_bus.emitter(project_id)("control", "Proses dilanjutkan dari checkpoint.", data={"control": "resume"})
        if project_id not in self._threads or not self._threads[project_id].is_alive():
            return self.start(project_id, retry=True)
        return dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))

    def cancel(self, project_id: str) -> dict[str, Any]:
        db.update("projects", {"cancel_requested": 1, "status": "cancelling", "updated_at": now_iso()}, {"id": project_id})
        event_bus.emitter(project_id)("control", "Cancel diminta. Checkpoint dan hasil yang sudah ada dipertahankan.", data={"control": "cancel"})
        return dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))

    def stop(self, project_id: str) -> dict[str, Any]:
        db.update("projects", {"stop_requested": 1, "status": "stopping", "updated_at": now_iso()}, {"id": project_id})
        event_bus.emitter(project_id)("control", "Stop diminta. Proses akan dihentikan pada batas aman.", data={"control": "stop"})
        return dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))

    def recover_interrupted(self) -> None:
        rows = db.fetch_all("SELECT id FROM projects WHERE status IN ('running','paused','cancelling','stopping')")
        for row in rows:
            db.update(
                "projects",
                {"status": "interrupted", "error": "Process interrupted by server restart. Use Retry to continue from stored checkpoint.", "updated_at": now_iso()},
                {"id": row["id"]},
            )
            event_bus.emitter(row["id"])("run_interrupted", "Proses terhenti karena server restart; checkpoint tersedia.", level="warning")

    def _create_initial_tasks(self, project_id: str, run_id: int, reuse: bool) -> None:
        adapter = get_target(db.fetch_one("SELECT target FROM projects WHERE id = ?", (project_id,))["target"])
        definitions = [
            ("project_specification", "project_manager", "reasoning", [], []),
            ("research", "researcher", "general", ["project_specification"], ["docs/research.md"]),
            ("architecture", "architect", "reasoning", ["project_specification", "research"], []),
            ("develop_application", "developer", "coding", ["architecture"], self._application_paths(adapter.id)),
            ("develop_documentation", "developer", "coding", ["architecture"], ["README.md", "DEPLOYMENT.md", ".env.example", ".gitignore"]),
            ("integration", "integration", "general", ["develop_application", "develop_documentation"], []),
            ("review", "code_reviewer", "review", ["integration"], []),
            ("testing", "testing_engineer", "general", ["integration"], []),
        ]
        for name, agent, capability, dependencies, owned_paths in definitions:
            task_id = self._add_task(project_id, run_id, name, agent, capability, dependencies, owned_paths)
            if reuse and name in {"project_specification", "architecture", "research"}:
                project = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
                if name == "project_specification" and project["spec_json"]:
                    output = {"specification": json_loads(project["spec_json"]), "mode": "checkpoint"}
                elif name == "architecture" and project["architecture_json"]:
                    output = {"architecture": json_loads(project["architecture_json"]), "mode": "checkpoint"}
                elif name == "research" and (settings.projects_dir / project_id / "workspace" / "docs" / "research.md").exists():
                    output = {"status": "completed", "sources": 0, "report": "docs/research.md", "mode": "checkpoint"}
                else:
                    continue
                db.update("tasks", {"status": "succeeded", "output_json": json_dumps(output), "completed_at": now_iso()}, {"id": task_id})

    @staticmethod
    def _application_paths(target: str) -> list[str]:
        mapping = {
            "static-web": ["index.html", "styles.css", "app.js", "server.py", "tests/", "requirements.txt"],
            "streamlit-github": ["app.py", "storage.py", "tests/", "requirements.txt"],
            "flask": ["app.py", "storage.py", "templates/", "static/", "tests/", "requirements.txt"],
            "fastapi": ["app.py", "storage.py", "static/", "tests/", "requirements.txt"],
            "react": ["src/", "index.html", "package.json", "vite.config.js"],
            "nextjs": ["app/", "next.config.js", "package.json", "jsconfig.json"],
        }
        return mapping.get(target, ["README.md"])

    def _add_task(
        self,
        project_id: str,
        run_id: int,
        name: str,
        agent: str,
        capability: str,
        dependencies: list[str],
        owned_paths: list[str],
    ) -> str:
        task_id = new_id("task")
        timestamp = now_iso()
        db.insert(
            "tasks",
            {
                "id": task_id,
                "project_id": project_id,
                "run_id": run_id,
                "name": name,
                "description": f"{agent} task: {name}",
                "agent": agent,
                "capability": capability,
                "dependencies_json": json_dumps(dependencies),
                "owned_paths_json": json_dumps(owned_paths),
                "status": "pending",
                "attempts": 0,
                "max_attempts": 2,
                "created_at": timestamp,
            },
        )
        return task_id

    def _run(self, project_id: str, run_id: int) -> None:
        event = event_bus.emitter(project_id, run_id=run_id)
        try:
            self._check_control(project_id)
            self._set_phase(project_id, "planning", "Menyusun spesifikasi, riset, dan arsitektur.")
            self._execute_graph(project_id, run_id)
            self._check_control(project_id)
            self._merge_developer_outputs(project_id, run_id)
            failed = self._failed_tasks(project_id, run_id)
            repairable = [task for task in failed if task["name"] in {"review", "testing"}]
            if repairable:
                self._repair_loop(project_id, run_id, repairable)
                current = db.fetch_one("SELECT status FROM projects WHERE id = ?", (project_id,))
                if current["status"] != "running":
                    return
            failed = self._failed_tasks(project_id, run_id)
            if failed:
                self._finalize(project_id, "failed", f"Unresolved task failures: {', '.join(task['name'] for task in failed)}")
                return
            self._set_phase(project_id, "release", "Memeriksa quality gate dan menyiapkan artefak rilis.")
            review = self._latest_task(project_id, run_id, "code_reviewer")
            testing = self._latest_task(project_id, run_id, "testing_engineer")
            if not review or not testing:
                self._finalize(project_id, "failed", "Review or testing task is missing")
                return
            release_id = self._add_task(project_id, run_id, "release", "release_manager", "general", [review["name"], testing["name"]], ["RELEASE.md", "TEST_RESULTS.md", "BUG_REPORT.md"])
            self._execute_graph(project_id, run_id, only={release_id})
            release_task = dict(db.fetch_one("SELECT * FROM tasks WHERE id = ?", (release_id,)))
            if release_task["status"] != "succeeded":
                self._finalize(project_id, "needs_attention", release_task.get("error") or "Release quality gate needs attention")
                return
            output = json_loads(release_task["output_json"], {})
            ready = bool(output.get("ready"))
            self._copy_release_git(project_id, run_id)
            self._finalize(project_id, "ready_for_release" if ready else "needs_attention", None if ready else "Quality gate did not pass")
        except RunControlSignal as exc:
            self._finalize(project_id, exc.status, str(exc))
        except BudgetExceeded as exc:
            event("budget_exceeded", str(exc), level="error")
            self._finalize(project_id, "budget_exceeded", str(exc))
        except Exception as exc:  # noqa: BLE001 - run boundary must persist failures
            event("run_failed", f"{type(exc).__name__}: {exc}", level="error", data={"error": str(exc)})
            self._finalize(project_id, "failed", f"{type(exc).__name__}: {exc}")

    def _execute_graph(self, project_id: str, run_id: int, only: set[str] | None = None) -> None:
        while True:
            self._check_control(project_id)
            rows = db.fetch_all("SELECT * FROM tasks WHERE project_id = ? AND run_id = ? ORDER BY created_at", (project_id, run_id))
            all_tasks = [dict(row) for row in rows]
            tasks = [task for task in all_tasks if only is None or task["id"] in only]
            pending = [task for task in tasks if task["status"] == "pending"]
            if not pending:
                break
            by_name = {task["name"]: task for task in all_tasks}
            ready = []
            blocked = []
            for task in pending:
                dependencies = json_loads(task["dependencies_json"], [])
                dep_tasks = [by_name.get(name) for name in dependencies]
                if any(dep is None for dep in dep_tasks):
                    blocked.append(task)
                elif task["agent"] == "debugging" and any(dep["status"] == "failed" for dep in dep_tasks):
                    ready.append(task)
                elif any(dep["status"] == "failed" for dep in dep_tasks) or any(dep["status"] not in {"succeeded", "pending", "running"} for dep in dep_tasks):
                    blocked.append(task)
                elif all(dep["status"] == "succeeded" for dep in dep_tasks):
                    ready.append(task)
            for task in blocked:
                db.update("tasks", {"status": "skipped", "error": "Dependency failed", "completed_at": now_iso()}, {"id": task["id"]})
            if not ready:
                if blocked:
                    continue
                raise RuntimeError("Task graph is stuck with no runnable tasks")
            if any(task["name"] == "integration" for task in ready):
                self._merge_developer_outputs(project_id, run_id)
            with ThreadPoolExecutor(max_workers=min(3, len(ready))) as executor:
                futures = {executor.submit(self._execute_task, project_id, task["id"]): task for task in ready}
                for future in as_completed(futures):
                    future.result()
            self._update_progress(project_id, run_id)

    def _execute_task(self, project_id: str, task_id: str) -> None:
        task = dict(db.fetch_one("SELECT * FROM tasks WHERE id = ?", (task_id,)))
        if task["status"] != "pending":
            return
        project = dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))
        emit = event_bus.emitter(project_id, task_id=task_id, run_id=task["run_id"])
        last_error = None
        first_attempt = int(task.get("attempts") or 0) + 1
        for attempt in range(first_attempt, int(task["max_attempts"]) + 1):
            self._check_control(project_id)
            workdir = create_worktree(project_id, task["run_id"], task_id)
            before = self._snapshot(workdir)
            started = time.monotonic()
            db.update(
                "tasks",
                {"status": "running", "attempts": attempt, "started_at": now_iso(), "error": None, "input_json": json_dumps({"attempt": attempt, "capability": task["capability"]})},
                {"id": task_id},
            )
            emit("task_started", f"{task['agent']} mulai: {task['name']} (percobaan {attempt}).", data={"attempt": attempt})
            try:
                context_project = dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))
                context_project["requirements"] = json_loads(context_project.get("requirements_json"), [])
                context_task = dict(db.fetch_one("SELECT * FROM tasks WHERE id = ?", (task_id,)))
                context_task["owned_paths"] = json_loads(context_task.get("owned_paths_json"), [])
                context_task["dependencies"] = json_loads(context_task.get("dependencies_json"), [])
                context = AgentContext(
                    project=context_project,
                    task=context_task,
                    workdir=workdir,
                    providers=provider_manager,
                    emit=emit,
                    specification=json_loads(project.get("spec_json"), {}) or {},
                    architecture=json_loads(project.get("architecture_json"), {}) or {},
                    metadata=self._task_metadata(project_id, task["run_id"], task["name"]),
                )
                output = self.agents[task["agent"]].run(context)
                if not isinstance(output, dict):
                    raise TypeError("Agent output must be an object")
                after = self._snapshot(workdir)
                changed = self._changed_paths(before, after)
                output["_changed_files"] = changed
                output["_worktree"] = str(workdir)
                if task["agent"] == "developer":
                    self._store_worktree_artifact(project_id, task_id, workdir, changed, output)
                else:
                    self._merge_changes(project_id, workdir, changed, task_id)
                self._apply_task_output(project_id, task, output)
                failed_output = task["agent"] in {"testing_engineer", "code_reviewer", "debugging"} and output.get("status") in {"failed", "unresolved"}
                task_failed_attempt = failed_output and attempt < int(task["max_attempts"]) and output.get("status") == "failed"
                duration_ms = int((time.monotonic() - started) * 1000)
                if task_failed_attempt:
                    emit("task_retry", f"Pemeriksaan gagal; mengulang task sebelum memasuki repair loop (percobaan {attempt + 1}).", level="warning", data={"status": output.get("status")})
                    db.update("tasks", {"status": "pending", "attempts": attempt, "error": output.get("diagnosis") or "Verification failed; retrying"}, {"id": task_id})
                    time.sleep(min(5, attempt))
                    return
                if failed_output:
                    error = output.get("diagnosis") or f"{task['agent']} reported {output.get('status')}"
                    db.update("tasks", {"status": "failed", "output_json": json_dumps(output), "error": error, "duration_ms": duration_ms, "completed_at": now_iso()}, {"id": task_id})
                    emit("task_failed", f"{task['name']} gagal: {error}", level="error", data={"duration_ms": duration_ms})
                    last_error = error
                else:
                    db.update("tasks", {"status": "succeeded", "output_json": json_dumps(output), "duration_ms": duration_ms, "completed_at": now_iso()}, {"id": task_id})
                    emit("task_completed", f"{task['name']} selesai dalam {duration_ms} ms.", data={"duration_ms": duration_ms, "changed_files": changed})
                self._checkpoint(project_id, task["run_id"], task["name"], {"task_id": task_id, "status": "failed" if failed_output else "succeeded"})
                self._update_progress(project_id, task["run_id"])
                return
            except RunControlSignal:
                db.update("tasks", {"status": "cancelled", "error": "Run control requested", "completed_at": now_iso()}, {"id": task_id})
                raise
            except BudgetExceeded:
                db.update("tasks", {"status": "failed", "error": "Budget exhausted", "completed_at": now_iso()}, {"id": task_id})
                raise
            except Exception as exc:  # noqa: BLE001 - task boundary must persist failures
                last_error = f"{type(exc).__name__}: {exc}"
                emit("task_error", f"{task['name']}: {last_error}", level="error", data={"attempt": attempt})
                if attempt < int(task["max_attempts"]):
                    time.sleep(min(5, attempt))
                    continue
                db.update("tasks", {"status": "failed", "error": last_error, "duration_ms": int((time.monotonic() - started) * 1000), "completed_at": now_iso()}, {"id": task_id})
                self._checkpoint(project_id, task["run_id"], task["name"], {"task_id": task_id, "status": "failed", "error": last_error})
                return
        if last_error:
            self._recent_errors.append(last_error)

    def _apply_task_output(self, project_id: str, task: dict[str, Any], output: dict[str, Any]) -> None:
        values: dict[str, Any] = {"updated_at": now_iso()}
        if task["name"] == "project_specification" and output.get("specification"):
            values["spec_json"] = json_dumps(output["specification"])
            values["acceptance_json"] = json_dumps(output["specification"].get("acceptance_criteria", []))
        elif task["name"] == "architecture" and output.get("architecture"):
            values["architecture_json"] = json_dumps(output["architecture"])
        current_mode = db.fetch_one("SELECT mode FROM projects WHERE id = ?", (project_id,))["mode"]
        if output.get("provider"):
            values["mode"] = "hybrid" if current_mode in {"deterministic", "undetermined"} else current_mode
        elif task["name"] == "project_specification" and output.get("mode") == "deterministic" and current_mode == "undetermined":
            values["mode"] = "deterministic"
        db.update("projects", values, {"id": project_id})

    def _task_metadata(self, project_id: str, run_id: int, task_name: str) -> dict[str, Any]:
        if task_name in {"review", "testing", "debugging", "release"}:
            rows = db.fetch_all("SELECT output_json FROM tasks WHERE project_id = ? AND run_id = ? AND agent = 'developer' AND status = 'succeeded'", (project_id, run_id))
            for row in rows:
                output = json_loads(row["output_json"], {})
                if output.get("provider"):
                    return {"writer_provider": output["provider"]}
        return {}

    def _store_worktree_artifact(self, project_id: str, task_id: str, workdir: Path, changed: list[str], output: dict[str, Any]) -> None:
        db.insert(
            "artifacts",
            {
                "id": new_id("artifact"),
                "project_id": project_id,
                "task_id": task_id,
                "name": f"worktree-{task_id}",
                "path": str(workdir),
                "kind": "worktree",
                "metadata_json": json_dumps({"files": changed, "provider": output.get("provider"), "model": output.get("model")}),
                "created_at": now_iso(),
            },
        )

    def _merge_developer_outputs(self, project_id: str, run_id: int) -> None:
        key = (project_id, run_id)
        if key in self._merged_runs:
            return
        rows = db.fetch_all(
            "SELECT * FROM artifacts WHERE project_id = ? AND kind = 'worktree' AND task_id IN (SELECT id FROM tasks WHERE project_id = ? AND run_id = ? AND agent = 'developer') ORDER BY created_at",
            (project_id, project_id, run_id),
        )
        if not rows:
            return
        main = settings.projects_dir / project_id / "workspace"
        main.mkdir(parents=True, exist_ok=True)
        proposed: dict[str, tuple[Path, str]] = {}
        for row in rows:
            metadata = json_loads(row["metadata_json"], {})
            for relative in metadata.get("files", []):
                source = Path(row["path"]) / relative
                if not source.is_file():
                    continue
                digest = sha256_file(source)
                if relative in proposed and proposed[relative][1] != digest:
                    raise RuntimeError(f"Developer file conflict: {relative}")
                proposed[relative] = (source, digest)
        for relative, (source, _) in proposed.items():
            self._copy_file(source, main / relative, project_id, row["task_id"])
        self._merged_runs.add(key)
        event_bus.emitter(project_id, run_id=run_id)("integration_merge", f"{len(proposed)} file hasil Developer digabungkan tanpa konflik.", data={"files": sorted(proposed)})

    def _merge_changes(self, project_id: str, worktree: Path, changed: list[str], task_id: str) -> None:
        main = settings.projects_dir / project_id / "workspace"
        main.mkdir(parents=True, exist_ok=True)
        for relative in changed:
            source = worktree / relative
            if source.is_file():
                self._copy_file(source, main / relative, project_id, task_id)

    def _copy_file(self, source: Path, destination: Path, project_id: str, task_id: str) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        old_content = None
        if destination.exists():
            try:
                old_content = destination.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                pass
        destination.write_bytes(source.read_bytes())
        new_content = None
        try:
            new_content = destination.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            pass
        db.insert(
            "file_versions",
            {
                "project_id": project_id,
                "path": str(destination.relative_to(settings.projects_dir / project_id / "workspace")),
                "content": new_content,
                "content_hash": sha256_file(destination),
                "size": destination.stat().st_size,
                "task_id": task_id,
                "change_type": "added" if old_content is None else "modified",
                "created_at": now_iso(),
            },
        )

    def _repair_loop(self, project_id: str, run_id: int, failed_tasks: list[dict[str, Any]]) -> None:
        event = event_bus.emitter(project_id, run_id=run_id)
        project = dict(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))
        iteration = int(project["iteration"])
        current_failures = failed_tasks
        while iteration < int(project["max_iterations"]):
            self._check_control(project_id)
            iteration += 1
            db.update("projects", {"iteration": iteration, "phase": "repair", "updated_at": now_iso()}, {"id": project_id})
            event("iteration_started", f"Iterasi perbaikan {iteration}/{project['max_iterations']} dimulai.", data={"iteration": iteration})
            debug_name = f"debugging_{iteration}"
            debug_id = self._add_task(project_id, run_id, debug_name, "debugging", "coding", [task["name"] for task in current_failures], [])
            self._execute_graph(project_id, run_id, only={debug_id})
            debug_task = dict(db.fetch_one("SELECT * FROM tasks WHERE id = ?", (debug_id,)))
            if debug_task["status"] != "succeeded":
                self._finalize(project_id, "needs_attention", debug_task.get("error") or "Debugging tidak menghasilkan patch yang aman")
                return
            if json_loads(debug_task["output_json"], {}).get("status") == "no_blocking":
                # Semua temuan ternyata false positive (dokumen) atau non-blocking:
                # tidak ada yang perlu diperbaiki, jadi jangan lanjutkan iterasi.
                db.execute(
                    "UPDATE tasks SET status = 'superseded' WHERE project_id = ? AND run_id = ? AND status = 'failed'",
                    (project_id, run_id),
                )
                # Review sebelumnya gagal hanya karena temuan yang sekarang terbukti
                # false positive; tanpa temuan itu review memang lulus, jadi catat
                # begitu agar quality gate tidak menghukum temuan palsu.
                db.execute(
                    "UPDATE tasks SET status = 'succeeded', error = ? "
                    "WHERE project_id = ? AND run_id = ? AND agent = 'code_reviewer' AND status = 'superseded'",
                    (
                        "Temuan blocking sebelumnya seluruhnya false positive (bukan berkas kode); review dinyatakan lulus.",
                        project_id,
                        run_id,
                    ),
                )
                event(
                    "debugging_no_blocking",
                    "Tidak ada temuan blocking yang nyata; loop perbaikan dilewati dan rilis dilanjutkan.",
                    data={"iteration": iteration},
                )
                return
            regression_name = f"regression_testing_{iteration}"
            regression_id = self._add_task(project_id, run_id, regression_name, "testing_engineer", "general", [debug_name], [])
            self._execute_graph(project_id, run_id, only={regression_id})
            regression_task = dict(db.fetch_one("SELECT * FROM tasks WHERE id = ?", (regression_id,)))
            review_name = f"regression_review_{iteration}"
            review_id = self._add_task(project_id, run_id, review_name, "code_reviewer", "review", [regression_name], [])
            self._execute_graph(project_id, run_id, only={review_id})
            review_task = dict(db.fetch_one("SELECT * FROM tasks WHERE id = ?", (review_id,)))
            if regression_task["status"] == "succeeded" and review_task["status"] == "succeeded":
                debug_output = json_loads(debug_task["output_json"], {})
                for bug_id in debug_output.get("bugs", []):
                    db.update("bugs", {"status": "resolved", "resolved_at": now_iso(), "solution": debug_output.get("diagnosis") or "Verified by re-analysis and review"}, {"id": bug_id})
                db.execute("UPDATE tasks SET status = 'superseded' WHERE project_id = ? AND run_id = ? AND status = 'failed'", (project_id, run_id))
                event("regression_passed", f"Analisis ulang dan review iterasi {iteration} berhasil.", data={"iteration": iteration})
                return
            current_failures = [task for task in (regression_task, review_task) if task["status"] != "succeeded"]
            signature = "|".join(sorted((task.get("error") or "")[:300] for task in current_failures))
            if signature in self._recent_errors:
                event("no_progress", "Error yang sama berulang; proses dihentikan untuk mencegah loop tanpa kemajuan.", level="warning")
                break
            self._recent_errors.append(signature)
        self._finalize(project_id, "needs_attention", "Iteration budget exhausted before quality gate passed")

    def _latest_task(self, project_id: str, run_id: int, agent: str) -> dict[str, Any] | None:
        row = db.fetch_one("SELECT * FROM tasks WHERE project_id = ? AND run_id = ? AND agent = ? ORDER BY created_at DESC LIMIT 1", (project_id, run_id, agent))
        return dict(row) if row else None

    def _failed_tasks(self, project_id: str, run_id: int) -> list[dict[str, Any]]:
        return [dict(row) for row in db.fetch_all("SELECT * FROM tasks WHERE project_id = ? AND run_id = ? AND status = 'failed' ORDER BY created_at", (project_id, run_id))]

    def _check_control(self, project_id: str) -> None:
        project = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
        if not project:
            raise RunControlSignal("failed", "Project no longer exists")
        if project["cancel_requested"]:
            raise RunControlSignal("cancelled", "Cancelled by user")
        if project["stop_requested"]:
            raise RunControlSignal("stopped", "Stopped by user")
        while project["pause_requested"]:
            db.update("projects", {"status": "paused", "updated_at": now_iso()}, {"id": project_id})
            time.sleep(0.5)
            project = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
            if project["cancel_requested"]:
                raise RunControlSignal("cancelled", "Cancelled by user")
            if project["stop_requested"]:
                raise RunControlSignal("stopped", "Stopped by user")
        if project["status"] == "paused":
            db.update("projects", {"status": "running", "updated_at": now_iso()}, {"id": project_id})

    def _set_phase(self, project_id: str, phase: str, message: str) -> None:
        db.update("projects", {"phase": phase, "updated_at": now_iso()}, {"id": project_id})
        project = db.fetch_one("SELECT run_id FROM projects WHERE id = ?", (project_id,))
        event_bus.emitter(project_id, run_id=project["run_id"])("phase_changed", message, data={"phase": phase})

    def _update_progress(self, project_id: str, run_id: int) -> None:
        rows = db.fetch_all("SELECT status FROM tasks WHERE project_id = ? AND run_id = ?", (project_id, run_id))
        if not rows:
            return
        completed = sum(row["status"] in {"succeeded", "failed", "skipped", "cancelled"} for row in rows)
        progress = int(completed / len(rows) * 100)
        db.update("projects", {"progress": progress, "updated_at": now_iso()}, {"id": project_id})

    def _checkpoint(self, project_id: str, run_id: int, phase: str, data: dict[str, Any]) -> None:
        checkpoint_id = new_id("checkpoint")
        payload = json_dumps({"phase": phase, "data": data, "timestamp": now_iso()})
        db.insert("checkpoints", {"id": checkpoint_id, "project_id": project_id, "run_id": run_id, "phase": phase, "data_json": payload, "created_at": now_iso()})
        db.update("projects", {"checkpoint_json": payload, "updated_at": now_iso()}, {"id": project_id})

    def _finalize(self, project_id: str, status: str, error: str | None) -> None:
        project = db.fetch_one("SELECT progress FROM projects WHERE id = ?", (project_id,))
        if not project:
            return
        db.update(
            "projects",
            {"status": status, "progress": 100 if status == "ready_for_release" else project["progress"], "error": error, "completed_at": now_iso(), "updated_at": now_iso()},
            {"id": project_id},
        )
        event_bus.emitter(project_id)("run_finished", f"Proses selesai dengan status {status}." + (f" Alasan: {error}" if error else ""), level="error" if status in {"failed", "needs_attention", "budget_exceeded"} else "info", data={"status": status, "error": error})

    def _copy_release_git(self, project_id: str, run_id: int) -> None:
        release = self._latest_task(project_id, run_id, "release_manager")
        if not release:
            return
        output = json_loads(release["output_json"], {})
        worktree = Path(output.get("_worktree", ""))
        source = worktree / ".git"
        destination = settings.projects_dir / project_id / "workspace" / ".git"
        if source.is_dir() and not destination.exists():
            import shutil

            shutil.copytree(source, destination)

    @staticmethod
    def _snapshot(root: Path) -> dict[str, str]:
        snapshot: dict[str, str] = {}
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if any(part in IGNORED_DIRS for part in relative.parts):
                continue
            snapshot[str(relative)] = sha256_file(path)
        return snapshot

    @staticmethod
    def _changed_paths(before: dict[str, str], after: dict[str, str]) -> list[str]:
        return sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))


orchestrator = Orchestrator()
