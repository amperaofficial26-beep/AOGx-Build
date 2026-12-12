from __future__ import annotations


def test_health_and_dashboard(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["execution"] == "static-analysis-only"
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "AOGI.Build" in dashboard.text


def test_project_intake_and_file_path_guard(client):
    response = client.post(
        "/api/projects",
        json={
            "name": "Tabunganku",
            "instruction": "Buatkan aplikasi penyimpan saldo tabungan dengan dashboard modern dan riwayat transaksi.",
            "target": "static-web",
            "auto_start": False,
            "requirements": ["Penyimpanan permanen", "Statistik"],
        },
    )
    assert response.status_code == 201
    project = response.json()
    assert project["status"] == "draft"
    assert project["requirements"] == ["Penyimpanan permanen", "Statistik"]
    traversal = client.get(f"/api/projects/{project['id']}/files/content", params={"path": "../../etc/passwd"})
    assert traversal.status_code == 400
    missing = client.get(f"/api/projects/{project['id']}/files/content", params={"path": "missing.txt"})
    assert missing.status_code == 404


def test_project_validation(client):
    response = client.post("/api/projects", json={"instruction": "short", "target": "static-web"})
    assert response.status_code == 422


def test_project_provider_usage(client):
    response = client.post("/api/projects", json={"instruction": "Build a persistent finance dashboard", "target": "static-web"})
    project_id = response.json()["id"]
    usage = client.get(f"/api/projects/{project_id}/provider-usage")
    assert usage.status_code == 200
    assert usage.json() == {"usage": []}
    assert client.get("/api/projects/does-not-exist/provider-usage").status_code == 404


def test_sensitive_workspace_file_is_not_exposed(client):
    from aogx_build.config import settings

    response = client.post("/api/projects", json={"instruction": "Build a persistent finance dashboard", "target": "static-web"})
    project_id = response.json()["id"]
    workspace = settings.projects_dir / project_id / "workspace"
    (workspace / ".env").write_text("SECRET=do-not-expose", encoding="utf-8")
    assert client.get(f"/api/projects/{project_id}/files/content", params={"path": ".env"}).status_code == 403


def test_tavily_unconfigured_is_honest(client):
    response = client.post("/api/tavily/search", json={"query": "test"})
    assert response.status_code == 409
    assert "not configured" in response.json()["detail"]


def test_optional_api_token(client, monkeypatch):
    from dataclasses import replace

    import aogx_build.main as main_module
    from aogx_build.config import settings

    monkeypatch.setattr(main_module, "settings", replace(settings, api_token="test-token"))
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/projects", headers={"Authorization": "Bearer test-token"}).status_code == 200
    assert client.get("/api/health").status_code == 200


def test_health_exposes_active_routes(client):
    from aogx_build.streamlit_config import apply_streamlit_secrets

    apply_streamlit_secrets({"GEMINI_API_KEY": "gemini-secret"})

    body = client.get("/api/health").json()
    assert body["providers"] == ["gemini"]
    assert body["build_routes_ready"] is True
    assert body["routes"]["coding"] == "gemini/gemini-2.5-flash"
