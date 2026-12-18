from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from aogx_build.api import routes

ROOT = Path(__file__).resolve().parents[1]


def test_task_dashboard_renders_project_operations_and_panels(monkeypatch):
    project = {
        "id": "task-demo",
        "name": "Demo Workspace",
        "target": "react",
        "status": "running",
        "progress": 42,
        "phase": "develop_application",
        "run_id": 3,
        "iteration": 1,
        "max_iterations": 3,
        "cost_used": 0.12,
        "created_at": "2026-12-18",
        "updated_at": "2026-12-18",
        "error": None,
    }
    tasks = [
        {
            "id": "task-1",
            "name": "research",
            "agent": "researcher",
            "status": "succeeded",
            "attempts": 1,
            "max_attempts": 2,
            "duration_ms": 1200,
            "dependencies": [],
            "owned_paths": ["docs/research.md"],
            "description": "Collect project sources",
            "output": {"sources": 2},
        },
        {
            "id": "task-2",
            "name": "develop_application",
            "agent": "developer",
            "status": "running",
            "attempts": 1,
            "max_attempts": 2,
            "duration_ms": 5000,
            "dependencies": ["architecture"],
            "owned_paths": ["src/"],
            "description": "Build the application",
            "output": {},
        },
        {
            "id": "task-3",
            "name": "testing",
            "agent": "testing_engineer",
            "status": "failed",
            "attempts": 2,
            "max_attempts": 2,
            "duration_ms": 8300,
            "dependencies": ["integration"],
            "owned_paths": [],
            "description": "Run static checks",
            "error": "test failure needs review",
            "output": {"status": "failed"},
        },
    ]
    monkeypatch.setattr(routes, "list_projects", lambda: [project])
    monkeypatch.setattr(routes, "get_project", lambda _project_id: project)
    monkeypatch.setattr(routes, "project_tasks", lambda _project_id: tasks)
    monkeypatch.setattr(
        routes,
        "project_bugs",
        lambda _project_id: [
            {
                "id": "bug-1",
                "title": "Review edge case",
                "description": "An edge case needs review.",
                "severity": "high",
                "status": "open",
                "file_path": "src/app.py",
                "line_number": 12,
            }
        ],
    )
    monkeypatch.setattr(
        routes,
        "project_events",
        lambda _project_id, after_id=0, limit=200: {
            "events": [
                {
                    "id": 1,
                    "type": "task_started",
                    "agent": "developer",
                    "message": "Developer started implementation.",
                    "level": "info",
                    "created_at": "2026-12-18T08:00:00",
                    "data": {"status": "running"},
                }
            ],
            "last_id": 1,
        },
    )
    monkeypatch.setattr(routes, "project_files", lambda _project_id: [])
    monkeypatch.setattr(routes, "project_research", lambda _project_id: [])
    monkeypatch.setattr(routes, "project_tests", lambda _project_id: [])
    monkeypatch.setattr(
        routes,
        "project_release",
        lambda _project_id: {
            "status": "running",
            "quality_gate": {},
            "acceptance_criteria": [],
            "artifacts": [],
            "external_actions": {},
        },
    )

    app = AppTest.from_file(ROOT / "app.py", default_timeout=30)
    app.session_state["aogi_page"] = "task"
    app.session_state["aogi_task_project"] = project["id"]
    app.run()

    assert not app.exception
    assert [tab.label.split("  ·")[0].strip() for tab in app.tabs] == ["◈  Task graph", "◷  Timeline", "⚑  Temuan", "▤  File & laporan"]
    rendered = "\n".join(item.value for item in app.markdown)
    assert "Task command center" in rendered
    assert "Agent workload" in rendered
    assert "Review edge case" in rendered
    assert "Aktivitas terbaru" in rendered
    assert "aogi-task-detail-grid" in rendered
    assert "aogi-task-detail-card is-running" in rendered
    assert "aogi-task-detail-card is-failed" in rendered
    assert "test failure needs review" in rendered
