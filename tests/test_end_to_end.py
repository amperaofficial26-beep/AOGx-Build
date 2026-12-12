from __future__ import annotations

import time

import pytest


def test_deterministic_end_to_end_build(client):
    response = client.post(
        "/api/projects",
        json={
            "name": "Tabunganku MVP",
            "instruction": "Buatkan aplikasi penyimpan saldo tabungan dengan dashboard modern, pemasukan, pengeluaran, kategori, riwayat transaksi, statistik, dan penyimpanan permanen.",
            "target": "static-web",
            "requirements": ["Responsif mobile"],
            "max_iterations": 2,
            "auto_start": True,
        },
    )
    assert response.status_code == 201
    project_id = response.json()["id"]
    deadline = time.monotonic() + 90
    project = None
    while time.monotonic() < deadline:
        project = client.get(f"/api/projects/{project_id}").json()
        if project["status"] in {"ready_for_release", "needs_attention", "failed", "cancelled", "stopped", "budget_exceeded"}:
            break
        time.sleep(0.25)
    assert project is not None
    assert project["status"] == "ready_for_release", project
    assert project["mode"] == "deterministic"
    assert project["progress"] == 100
    assert project["specification"]["features"]
    assert project["architecture"]["framework"] == "vanilla"
    tasks = client.get(f"/api/projects/{project_id}/tasks").json()
    assert {task["agent"] for task in tasks} >= {"project_manager", "researcher", "architect", "developer", "integration", "code_reviewer", "testing_engineer", "release_manager"}
    assert all(task["status"] == "succeeded" for task in tasks)
    tests = client.get(f"/api/projects/{project_id}/tests").json()
    categories = {test["command"].get("category") for test in tests}
    # Pipeline is analysis-only: static evidence exists, execution evidence must not.
    assert "analysis-static" in categories
    assert "ui-static" in categories
    assert "feature-static" in categories
    assert not categories & {"server-smoke", "dependency", "test", "build"}
    assert not any(test["status"] == "failed" for test in tests)
    files = client.get(f"/api/projects/{project_id}/files").json()
    paths = {item["path"] for item in files}
    assert {"index.html", "app.js", "styles.css", "README.md", "RELEASE.md", "TEST_RESULTS.md", "BUG_REPORT.md"} <= paths
    events = client.get(f"/api/projects/{project_id}/events").json()["events"]
    assert any(event["type"] == "research_skipped" for event in events)
    quality = project["quality_gate"]
    assert quality["ready"] is True
    assert quality["status"] == "READY FOR RELEASE"
    assert all(quality["checks"].values())


@pytest.mark.parametrize("target", ["static-web", "react", "nextjs", "flask", "fastapi", "streamlit-github"])
def test_every_target_reaches_ready_for_release(client, target):
    """Analisis statis tidak boleh memblokir build karena temuan palsu.

    Bug: target React/Next.js selalu berakhir `needs_attention` — pemeriksaan
    keseimbangan bracket membaca `</div>` sebagai regex literal, menandai
    temuan blocking, lalu debugging tidak punya patch sehingga run gagal.
    """
    response = client.post(
        "/api/projects",
        json={
            "instruction": "buatkan aplikasi kasir dengan login dan penyimpanan permanen",
            "target": target,
            "max_iterations": 2,
            "auto_start": True,
        },
    )
    assert response.status_code == 201
    project_id = response.json()["id"]
    deadline = time.monotonic() + 90
    project = None
    while time.monotonic() < deadline:
        project = client.get(f"/api/projects/{project_id}").json()
        if project["status"] in {"ready_for_release", "needs_attention", "failed", "cancelled", "stopped", "budget_exceeded"}:
            break
        time.sleep(0.25)
    events = client.get(f"/api/projects/{project_id}/events").json()["events"]
    reasons = [event["message"] for event in events if event["type"] in {"debugging_unresolved", "review_completed"}]
    assert project["status"] == "ready_for_release", (target, project["status"], reasons)
    tests = client.get(f"/api/projects/{project_id}/tests").json()
    assert not [test for test in tests if test["status"] == "failed"]
    assert project["quality_gate"]["ready"] is True
