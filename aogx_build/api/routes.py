from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse

from ..config import settings
from ..db import create_project_record, db
from ..events import get_events
from ..orchestrator import orchestrator
from ..providers.manager import provider_manager
from ..sandbox.runner import IGNORED_DIRS, sandbox_manager
from ..schemas import (
    ControlRequest,
    ProjectCreate,
    ProviderUpdate,
    RouteUpdate,
    TavilyRequest,
)
from ..security import safe_join
from ..targets import get_target, list_targets
from ..utils import json_dumps, json_loads, new_id, now_iso, slugify, truncate

router = APIRouter(prefix="/api")


def _project_view(row: Any) -> dict[str, Any]:
    value = dict(row)
    field_map = {
        "requirements_json": ("requirements", []),
        "spec_json": ("specification", {}),
        "architecture_json": ("architecture", {}),
        "acceptance_json": ("acceptance_criteria", []),
        "quality_gate_json": ("quality_gate", {}),
        "checkpoint_json": ("checkpoint", {}),
    }
    for key, (parsed_key, default) in field_map.items():
        if key in value:
            value[parsed_key] = json_loads(value.pop(key), default)
    for key in ("pause_requested", "cancel_requested", "stop_requested"):
        value.pop(key, None)
    return value


def _task_view(row: Any) -> dict[str, Any]:
    value = dict(row)
    for key in ("dependencies_json", "owned_paths_json", "input_json", "output_json"):
        if key in value:
            parsed_key = key[:-5]
            value[parsed_key] = json_loads(value.pop(key), [] if parsed_key in {"dependencies", "owned_paths"} else {})
    output = value.get("output") or {}
    for key in list(output):
        if key.startswith("_"):
            output.pop(key)
    return value


def _test_view(row: Any) -> dict[str, Any]:
    value = dict(row)
    value["command"] = json_loads(value["command"], {})
    return value


def _workspace(project_id: str) -> Path:
    return settings.projects_dir / project_id / "workspace"


def _require_project(project_id: str) -> dict[str, Any]:
    row = db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,))
    if not row:
        raise HTTPException(404, "Project not found")
    return dict(row)


@router.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": settings.version,
        "timestamp": now_iso(),
        "sandbox": sandbox_manager.status(),
        "providers_configured": len(provider_manager.configured_providers()),
        "tavily_configured": bool(provider_manager.get_tavily()),
    }


@router.get("/targets")
def targets() -> list[dict[str, str]]:
    return list_targets()


@router.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    rows = db.fetch_all("SELECT * FROM projects ORDER BY created_at DESC")
    return [_project_view(row) for row in rows]


@router.post("/projects", status_code=201)
def create_project(payload: ProjectCreate) -> dict[str, Any]:
    get_target(payload.target)
    project_id = new_id("project")
    name = payload.name or slugify(payload.instruction.split("\n")[0][:80], "aogi-project")
    create_project_record(
        project_id,
        name,
        payload.instruction,
        payload.target,
        payload.framework,
        payload.requirements,
        payload.max_iterations,
        payload.token_budget,
        payload.monetary_budget,
        payload.max_duration_seconds,
    )
    workspace = _workspace(project_id)
    workspace.mkdir(parents=True, exist_ok=True)
    from ..events import event_bus

    event_bus.emitter(project_id)("project_created", f"Proyek '{name}' dibuat.", data={"target": payload.target})
    if payload.auto_start:
        orchestrator.start(project_id)
    return _project_view(db.fetch_one("SELECT * FROM projects WHERE id = ?", (project_id,)))


@router.get("/projects/{project_id}")
def get_project(project_id: str) -> dict[str, Any]:
    return _project_view(_require_project(project_id))


@router.post("/projects/{project_id}/start")
def start_project(project_id: str) -> dict[str, Any]:
    _require_project(project_id)
    return _project_view(orchestrator.start(project_id))


@router.post("/projects/{project_id}/pause")
def pause_project(project_id: str, payload: ControlRequest | None = None) -> dict[str, Any]:
    _require_project(project_id)
    return _project_view(orchestrator.pause(project_id))


@router.post("/projects/{project_id}/resume")
def resume_project(project_id: str, payload: ControlRequest | None = None) -> dict[str, Any]:
    _require_project(project_id)
    return _project_view(orchestrator.resume(project_id))


@router.post("/projects/{project_id}/cancel")
def cancel_project(project_id: str, payload: ControlRequest | None = None) -> dict[str, Any]:
    _require_project(project_id)
    return _project_view(orchestrator.cancel(project_id))


@router.post("/projects/{project_id}/stop")
def stop_project(project_id: str, payload: ControlRequest | None = None) -> dict[str, Any]:
    _require_project(project_id)
    return _project_view(orchestrator.stop(project_id))


@router.post("/projects/{project_id}/retry")
def retry_project(project_id: str, payload: ControlRequest | None = None) -> dict[str, Any]:
    _require_project(project_id)
    return _project_view(orchestrator.start(project_id, retry=True))


@router.get("/projects/{project_id}/tasks")
def project_tasks(project_id: str) -> list[dict[str, Any]]:
    _require_project(project_id)
    run_id = _require_project(project_id)["run_id"]
    rows = db.fetch_all("SELECT * FROM tasks WHERE project_id = ? AND run_id = ? ORDER BY created_at", (project_id, run_id))
    return [_task_view(row) for row in rows]


@router.get("/projects/{project_id}/events")
def project_events(project_id: str, after_id: int = 0, limit: int = Query(default=200, ge=1, le=1000)) -> dict[str, Any]:
    _require_project(project_id)
    events = get_events(project_id, after_id, limit)
    for event in events:
        event["data"] = json_loads(event.pop("data_json", None), {})
    return {"events": events, "last_id": events[-1]["id"] if events else after_id}


@router.get("/projects/{project_id}/events/stream")
async def stream_events(project_id: str, request: Request, after_id: int = 0):
    _require_project(project_id)

    async def generator():
        last_id = after_id
        while True:
            if await request.is_disconnected():
                break
            events = get_events(project_id, last_id, 200)
            for event in events:
                last_id = event["id"]
                event["data"] = json_loads(event.pop("data_json", None), {})
                yield f"id: {event['id']}\nevent: activity\ndata: {json_dumps(event)}\n\n"
            if not events:
                yield ": keepalive\n\n"
            import asyncio

            await asyncio.sleep(0.5)

    return StreamingResponse(generator(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/projects/{project_id}/research")
def project_research(project_id: str) -> list[dict[str, Any]]:
    _require_project(project_id)
    rows = db.fetch_all("SELECT * FROM research_items WHERE project_id = ? ORDER BY created_at", (project_id,))
    result = []
    for row in rows:
        value = dict(row)
        value["metadata"] = json_loads(value.pop("metadata_json", None), {})
        result.append(value)
    return result


@router.get("/projects/{project_id}/tests")
def project_tests(project_id: str) -> list[dict[str, Any]]:
    _require_project(project_id)
    rows = db.fetch_all("SELECT * FROM test_runs WHERE project_id = ? ORDER BY created_at DESC", (project_id,))
    return [_test_view(row) for row in rows]


@router.get("/projects/{project_id}/bugs")
def project_bugs(project_id: str) -> list[dict[str, Any]]:
    _require_project(project_id)
    return [dict(row) for row in db.fetch_all("SELECT * FROM bugs WHERE project_id = ? ORDER BY created_at DESC", (project_id,))]


@router.get("/projects/{project_id}/files")
def project_files(project_id: str) -> list[dict[str, Any]]:
    _require_project(project_id)
    root = _workspace(project_id)
    files = []
    if root.exists():
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if any(part in IGNORED_DIRS for part in relative.parts):
                continue
            files.append({"path": str(relative), "size": path.stat().st_size, "extension": path.suffix})
    return files


@router.get("/projects/{project_id}/files/content")
def project_file_content(project_id: str, path: str = Query(..., min_length=1)) -> dict[str, Any]:
    _require_project(project_id)
    try:
        file_path = safe_join(_workspace(project_id), path)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not file_path.is_file():
        raise HTTPException(404, "File not found")
    if (
        any(part in IGNORED_DIRS or part.startswith(".env") for part in file_path.relative_to(_workspace(project_id)).parts)
        or file_path.suffix in {".pem", ".key"}
    ):
        raise HTTPException(403, "File is not available for display")
    if file_path.stat().st_size > 2_000_000:
        raise HTTPException(413, "File is too large to display")
    try:
        content = file_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise HTTPException(415, "Binary file cannot be displayed") from None
    return {"path": path, "content": content, "size": file_path.stat().st_size}


@router.get("/projects/{project_id}/files/history")
def project_file_history(project_id: str, path: str = Query(..., min_length=1)) -> list[dict[str, Any]]:
    _require_project(project_id)
    rows = db.fetch_all("SELECT id, path, content_hash, size, task_id, change_type, created_at FROM file_versions WHERE project_id = ? AND path = ? ORDER BY id DESC", (project_id, path))
    return [dict(row) for row in rows]


@router.get("/projects/{project_id}/release")
def project_release(project_id: str) -> dict[str, Any]:
    project = _require_project(project_id)
    artifacts = [dict(row) for row in db.fetch_all("SELECT * FROM artifacts WHERE project_id = ? ORDER BY created_at DESC", (project_id,))]
    for artifact in artifacts:
        artifact["metadata"] = json_loads(artifact.pop("metadata_json", None), {})
    return {
        "status": project["status"],
        "quality_gate": json_loads(project["quality_gate_json"], {}),
        "acceptance_criteria": json_loads(project["acceptance_json"], []),
        "artifacts": artifacts,
        "external_actions": {"pushed": False, "deployed": False, "note": "External actions require explicit user approval and are not performed by this MVP."},
    }


@router.get("/projects/{project_id}/download")
def download_project(project_id: str) -> Response:
    _require_project(project_id)
    root = _workspace(project_id)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if any(part in IGNORED_DIRS for part in relative.parts):
                continue
            archive.write(path, str(relative))
    project = _require_project(project_id)
    filename = f"{slugify(project['name'])}-source.zip"
    return Response(buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f"attachment; filename={filename}"})


@router.post("/projects/{project_id}/preview/start")
def start_preview(project_id: str) -> dict[str, Any]:
    project = _require_project(project_id)
    workspace = _workspace(project_id)
    if not workspace.exists():
        raise HTTPException(409, "Project workspace is not ready")
    adapter = get_target(project["target"])
    for command in adapter.install_commands:
        result = sandbox_manager.run(command, workspace, timeout=600, network=True, memory_mb=1536)
        if not result.success:
            raise HTTPException(500, f"Dependency installation failed: {result.stderr[-2000:]}")
    try:
        return sandbox_manager.start_server(project_id, workspace, adapter.run_command)
    except Exception as exc:
        raise HTTPException(500, str(exc)) from exc


@router.post("/projects/{project_id}/preview/stop")
def stop_preview(project_id: str) -> dict[str, Any]:
    _require_project(project_id)
    sandbox_manager.stop_server(project_id)
    return {"status": "stopped"}


@router.get("/projects/{project_id}/preview/{path:path}")
def preview_proxy(project_id: str, path: str):
    _require_project(project_id)
    server = sandbox_manager.servers.get(project_id)
    if not server:
        raise HTTPException(409, "Preview is not running")
    url = f"http://127.0.0.1:{server['port']}/{path}"
    try:
        response = httpx.get(url, timeout=30)
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"Preview upstream failed: {exc}") from exc
    headers = {"Content-Type": response.headers.get("content-type", "application/octet-stream")}
    if "cache-control" in response.headers:
        headers["Cache-Control"] = response.headers["cache-control"]
    return Response(response.content, status_code=response.status_code, headers=headers)


@router.get("/providers")
def list_providers() -> dict[str, Any]:
    return {"providers": provider_manager.list_provider_views(), "routes": provider_manager.get_routes()}


@router.put("/providers/{provider_id}")
def update_provider(provider_id: str, payload: ProviderUpdate) -> dict[str, Any]:
    try:
        provider_manager.set_credentials(provider_id, payload.api_key, payload.enabled, payload.clear_key)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    return provider_manager.get_provider_view(provider_id)


@router.post("/providers/{provider_id}/test")
def test_provider(provider_id: str) -> dict[str, Any]:
    if provider_id not in {item["id"] for item in provider_manager.list_provider_views()}:
        raise HTTPException(404, "Unknown provider")
    return provider_manager.test_connection(provider_id)


@router.get("/providers/{provider_id}/models")
def provider_models(provider_id: str) -> dict[str, Any]:
    if provider_id == "tavily":
        return {"provider": provider_id, "models": []}
    try:
        return {"provider": provider_id, "models": provider_manager.list_models(provider_id)}
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)) from exc


@router.put("/providers/config/routes")
def update_routes(payload: RouteUpdate) -> dict[str, Any]:
    valid = {item["id"] for item in provider_manager.list_provider_views()}
    for route in payload.routes.values():
        candidates = [route, *route.get("fallbacks", [])]
        for candidate in candidates:
            if candidate.get("provider") not in valid or candidate.get("provider") == "tavily":
                raise HTTPException(400, "Route contains an invalid chat provider")
    provider_manager.set_routes(payload.routes)
    return {"routes": provider_manager.get_routes()}


@router.post("/tavily/{action}")
def tavily_action(action: str, payload: TavilyRequest) -> dict[str, Any]:
    client = provider_manager.get_tavily()
    if not client:
        raise HTTPException(409, "Tavily is not configured")
    if action == "search":
        if not payload.query:
            raise HTTPException(422, "query is required")
        result = client.search(payload.query)
        if payload.project_id:
            _require_project(payload.project_id)
            for item in result.get("results", []):
                if not item.get("url"):
                    continue
                db.insert(
                    "research_items",
                    {
                        "id": new_id("research"),
                        "project_id": payload.project_id,
                        "query": payload.query,
                        "title": str(item.get("title") or item.get("url")),
                        "url": str(item["url"]),
                        "content": truncate(str(item.get("content") or ""), 20000),
                        "score": item.get("score"),
                        "source": "tavily-search-api",
                        "metadata_json": json_dumps({"published_date": item.get("published_date")}),
                        "created_at": now_iso(),
                    },
                )
        return result
    if action == "extract":
        if not payload.urls:
            raise HTTPException(422, "urls is required")
        return client.extract(payload.urls, query=payload.query)
    if action == "crawl":
        if not payload.url or not payload.instructions:
            raise HTTPException(422, "url and instructions are required")
        return client.crawl(payload.url, payload.instructions)
    if action == "research":
        if not payload.input:
            raise HTTPException(422, "input is required")
        return client.research(payload.input)
    raise HTTPException(404, "Unsupported Tavily action")


@router.get("/projects/{project_id}/provider-usage")
def project_provider_usage(project_id: str) -> dict[str, Any]:
    _require_project(project_id)
    return provider_manager.get_project_provider_view(project_id)


@router.get("/providers/usage")
def provider_usage() -> dict[str, Any]:
    recent = [dict(row) for row in db.fetch_all("SELECT * FROM provider_usage ORDER BY created_at DESC LIMIT 100")]
    aggregate = [dict(row) for row in db.fetch_all("SELECT provider, model, capability, status, COUNT(*) as requests, SUM(input_tokens) as input_tokens, SUM(output_tokens) as output_tokens, SUM(cost) as cost, AVG(duration_ms) as avg_duration_ms FROM provider_usage GROUP BY provider, model, capability, status ORDER BY requests DESC")]
    return {"recent": recent, "aggregate": aggregate}
