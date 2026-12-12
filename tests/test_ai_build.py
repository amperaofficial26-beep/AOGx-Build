from __future__ import annotations

import json
import re
import time

from aogx_build.providers.base import ChatResponse, ModelInfo
from aogx_build.providers.manager import provider_manager
from aogx_build.streamlit_config import apply_streamlit_secrets

SYSTEM_PROMPTS = {
    "spec": "senior project manager",
    "review": "reviewer",
    "developer": "senior software engineer",
}


def file_content(path: str) -> str:
    """Isi file "buatan AI" yang lolos pemeriksaan statis pipeline."""
    lowered = path.lower()
    if lowered.endswith(".html"):
        return (
            '<!doctype html><html lang="id"><head><meta charset="utf-8"/>'
            '<meta name="viewport" content="width=device-width,initial-scale=1"/>'
            "<title>AI-GENERATED</title><style>@media(max-width:600px){body{}}</style>"
            "</head><body><main>AI-GENERATED</main></body></html>\n"
        )
    if lowered.endswith(".css"):
        return "/* AI-GENERATED */\n@media(max-width:600px){main{padding:8px}}\n"
    if lowered.endswith((".js", ".jsx")):
        return "// AI-GENERATED\nlocalStorage.setItem('aogi', 'ai');\n"
    if lowered.endswith(".py"):
        return "# AI-GENERATED\nprint('ok')\n"
    if lowered.endswith(".json"):
        return "{}\n"
    if lowered.endswith(".md"):
        return "# AI-GENERATED\n\nPenyimpanan data permanen memakai localStorage.\n"
    return "AI-GENERATED=1\n"


class FakeGemini:
    """Provider palsu: membuktikan pipeline memakai route AI, tanpa jaringan."""

    id = "gemini"
    name = "Fake Gemini"
    docs_url = "https://example.invalid"
    capabilities = ("general", "reasoning", "coding", "vision")

    def __init__(self) -> None:
        self.calls: list[str] = []

    def list_models(self, api_key: str) -> list[ModelInfo]:
        return [ModelInfo(id="gemini-2.5-flash", name="Gemini 2.5 Flash")]

    def complete(self, api_key, model, messages, max_tokens=6000, temperature=None):  # noqa: ANN001
        system = str(messages[0]["content"])
        self.calls.append(system[:40])
        if SYSTEM_PROMPTS["developer"] in system:
            owned = json.loads(re.search(r"Owned paths: (\[.*?\])", str(messages[1]["content"]), re.S).group(1))
            files = [
                {"path": item, "content": file_content(item)}
                for item in owned
                if not item.endswith("/") and item
            ]
            payload = {"files": files}
        elif SYSTEM_PROMPTS["spec"] in system:
            payload = {
                "name": "Kasir AI",
                "summary": "Aplikasi kasir",
                "app_type": "web application",
                "target_users": ["kasir"],
                "features": ["Penyimpanan data permanen"],
                "assumptions": [],
                "acceptance_criteria": [],
            }
        else:
            payload = {"findings": []}
        return ChatResponse(text=json.dumps(payload), provider="gemini", model=model)


def test_ai_build_runs_when_keys_live_in_secrets(client, monkeypatch):
    """Key di Streamlit secrets harus mengaktifkan jalur AI untuk build.

    Dulu `apply_streamlit_secrets` hanya membuat route "chat", sehingga build
    tetap memakai template deterministik walau provider lengkap terpasang.
    """
    fake = FakeGemini()
    monkeypatch.setitem(provider_manager.providers, "gemini", fake)
    summary = apply_streamlit_secrets({"GEMINI_API_KEY": "gemini-secret"})
    assert summary["missing_build_routes"] == []

    response = client.post(
        "/api/projects",
        json={
            "instruction": "buatkan aplikasi kasir dengan penyimpanan permanen",
            "target": "static-web",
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
    types = {event["type"] for event in events}
    assert "code_generation_completed" in types
    assert "provider_success" in types
    assert project["status"] == "ready_for_release", (project["status"], sorted(types))
    assert project["mode"] in {"ai", "hybrid"}  # kode dihasilkan model, bukan template

    files = client.get(f"/api/projects/{project_id}/files").json()
    index = client.get(
        f"/api/projects/{project_id}/files/content", params={"path": "index.html"}
    ).json()
    assert any(item["path"] == "index.html" for item in files)
    assert "AI-GENERATED" in index["content"]
