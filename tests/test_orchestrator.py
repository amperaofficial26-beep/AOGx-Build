from __future__ import annotations

from aogx_build.db import db
from aogx_build.orchestrator import orchestrator


def test_failed_verification_retries_with_next_attempt(client, monkeypatch):
    response = client.post(
        "/api/projects",
        json={"instruction": "Build a persistent dashboard", "target": "static-web", "auto_start": False},
    )
    project_id = response.json()["id"]
    run_id = response.json()["run_id"]
    task_id = orchestrator._add_task(project_id, run_id, "testing", "testing_engineer", "general", [], [])

    class FlakyTestingAgent:
        def __init__(self) -> None:
            self.attempts: list[int] = []

        def run(self, context):
            self.attempts.append(context.task["attempts"])
            return {"status": "failed" if len(self.attempts) == 1 else "passed"}

    agent = FlakyTestingAgent()
    monkeypatch.setitem(orchestrator.agents, "testing_engineer", agent)

    orchestrator._execute_task(project_id, task_id)
    first = dict(db.fetch_one("SELECT status, attempts FROM tasks WHERE id = ?", (task_id,)))
    assert first == {"status": "pending", "attempts": 1}

    orchestrator._execute_task(project_id, task_id)
    second = dict(db.fetch_one("SELECT status, attempts FROM tasks WHERE id = ?", (task_id,)))
    assert second == {"status": "succeeded", "attempts": 2}
    assert agent.attempts == [1, 2]


def test_project_manager_derives_app_name_from_idea():
    """Spesifikasi harus memakai nama aplikasi, bukan perintah mentah."""
    from aogx_build.agents.project_manager import ProjectManagerAgent

    infer = ProjectManagerAgent._infer_name
    assert infer("buatkan saya aplikasi chatbot", "streamlit") == "Chatbot"
    assert infer("/react buatkan aplikasi kasir", "react") == "Kasir"
    assert infer("buatkan dashboard keuangan dengan SQLite", "static-web") == "Dashboard Keuangan SQLite"
    # Pertanyaan kemampuan tidak punya objek: jangan pakai sisa kalimat ("Nggak").
    assert infer("bisa buat aplikasi nggak", "streamlit") == "Aplikasi Streamlit"


def test_created_project_without_name_uses_app_name(client):
    response = client.post("/api/projects", json={"instruction": "buatkan saya aplikasi chatbot"})
    assert response.status_code == 201
    assert response.json()["name"] == "Chatbot"
