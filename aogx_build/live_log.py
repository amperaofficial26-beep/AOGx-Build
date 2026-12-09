"""Live log build ala editor AI: langkah nyata dari event backend + loader logo berputar.

Semua baris log berasal dari tabel ``events`` dan ``file_versions``/worktree backend;
tidak ada langkah yang dikarang. HTML dibuat satu baris (tanpa newline) agar aman
dirender oleh ``st.markdown(..., unsafe_allow_html=True)``.
"""

from __future__ import annotations

import base64
import re
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any

from .db import db
from .events import get_events
from .security import safe_join
from .utils import json_loads

ROOT = Path(__file__).resolve().parent.parent
CSS_PATH = Path(__file__).with_name("live_log.css")
LOGO_PATH = ROOT / "assets" / "aogx-logo-mini.png"

AGENT_LABELS = {
    "project_manager": "Project Manager",
    "researcher": "Researcher",
    "architect": "Architect",
    "developer": "Developer",
    "integration": "Integration",
    "code_reviewer": "Code Reviewer",
    "testing_engineer": "Testing Engineer",
    "debugging": "Debugging",
    "release_manager": "Release Manager",
}

# Kata kerja yang tampil di samping logo, sesuai pekerjaan agent yang sedang berjalan.
AGENT_VERBS = {
    "project_manager": "Thinking",
    "architect": "Thinking",
    "researcher": "Reading",
    "developer": "Writing",
    "integration": "Writing",
    "debugging": "Writing",
    "code_reviewer": "Reviewing",
    "testing_engineer": "Testing",
    "release_manager": "Packaging",
}

SENSITIVE_SUFFIXES = {".pem", ".key"}
PREVIEW_LINES = 14
MAX_LOG_ITEMS = 60
MAX_FILES_PER_TASK = 12
PREVIEWED_FILES = 2


def load_css() -> str:
    return CSS_PATH.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def _logo_data_uri() -> str:
    data = base64.b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


def humanize(value: str | None) -> str:
    return str(value or "").replace("_", " ").strip().capitalize()


def agent_label(agent: str | None) -> str:
    return AGENT_LABELS.get(agent or "", humanize(agent) or "Agent")


def verb_for(agent: str | None) -> str:
    return AGENT_VERBS.get(agent or "", "Thinking")


def loader_html(verb: str = "Thinking", detail: str = "") -> str:
    """Logo kecil berputar (pelan-cepat-pelan-cepat) + teks dengan glow berjalan."""
    dots = "".join(f'<i style="animation-delay:{index * 0.2}s">.</i>' for index in range(3))
    extra = f'<span class="aogi-detail">{escape(detail)}</span>' if detail else ""
    return (
        '<div class="aogi-loader" role="status" aria-live="polite">'
        f'<span class="aogi-logo-wrap"><img class="aogi-spin" src="{_logo_data_uri()}" alt=""></span>'
        f'<span class="aogi-glow">{escape(verb)}<span class="aogi-dots">{dots}</span></span>'
        f"{extra}</div>"
    )


def current_activity(tasks: list[dict[str, Any]]) -> tuple[str, str]:
    running = next((task for task in tasks if task.get("status") == "running"), None)
    if not running:
        return "Thinking", ""
    return verb_for(running.get("agent")), f"{agent_label(running.get('agent'))} · {humanize(running.get('name'))}"


def _file_preview(project_id: str, task_id: str | None, path: str) -> list[str] | None:
    """Baca isi file dari worktree task, riwayat file, atau workspace (dibatasi dan aman)."""
    if Path(path).suffix.lower() in SENSITIVE_SUFFIXES or any(part.startswith(".env") for part in Path(path).parts):
        return None
    text: str | None = None
    try:
        if task_id:
            row = db.fetch_one("SELECT path FROM artifacts WHERE project_id = ? AND task_id = ? AND kind = 'worktree' ORDER BY created_at DESC LIMIT 1", (project_id, task_id))
            if row:
                candidate = safe_join(Path(row["path"]), path)
                if candidate.is_file() and candidate.stat().st_size <= 200_000:
                    text = candidate.read_text(encoding="utf-8")
        if text is None:
            row = db.fetch_one("SELECT content FROM file_versions WHERE project_id = ? AND path = ? AND content IS NOT NULL ORDER BY id DESC LIMIT 1", (project_id, path))
            if row:
                text = row["content"]
    except (ValueError, OSError, UnicodeDecodeError):
        return None
    if text is None:
        return None
    lines = text.splitlines()
    shown = lines[:PREVIEW_LINES]
    if len(lines) > PREVIEW_LINES:
        shown.append(f"… {len(lines) - PREVIEW_LINES} baris lainnya")
    return shown


STARTED_PATTERN = re.compile(r"^(\w+) mulai: (\w+)")


def build_log(project_id: str, limit: int = 1000) -> list[dict[str, Any]]:
    """Ubah event backend menjadi daftar item log berurutan."""
    items: list[dict[str, Any]] = []
    task_agents = {row["id"]: row["agent"] for row in db.fetch_all("SELECT id, agent FROM tasks WHERE project_id = ?", (project_id,))}
    for event in get_events(project_id, after_id=0, limit=limit):
        data = json_loads(event.get("data_json"), {}) or {}
        kind = event["type"]
        level = event.get("level") or "info"
        status = {"error": "error", "warning": "warn"}.get(level, "ok")
        if kind == "task_started":
            match = STARTED_PATTERN.match(event["message"])
            text = f"{agent_label(match.group(1))} mulai: {humanize(match.group(2))}" if match else event["message"]
            items.append({"kind": "text", "text": text})
            continue
        if kind == "task_completed":
            files = [str(item) for item in data.get("changed_files") or []]
            verb = "Edited" if task_agents.get(event.get("task_id")) == "debugging" else "Created"
            for path in files[:MAX_FILES_PER_TASK]:
                items.append({"kind": "file", "verb": verb, "path": path, "task_id": event.get("task_id"), "status": "ok"})
            if len(files) > MAX_FILES_PER_TASK:
                items.append({"kind": "text", "text": f"+{len(files) - MAX_FILES_PER_TASK} file lainnya"})
            items.append({"kind": "step", "text": event["message"], "status": "ok"})
            continue
        if kind.endswith("_started"):
            items.append({"kind": "text", "text": event["message"]})
            continue
        items.append({"kind": "step", "text": event["message"], "status": status})
    return items


def render_log_html(project_id: str, items: list[dict[str, Any]] | None = None) -> str:
    items = build_log(project_id) if items is None else items
    hidden = max(0, len(items) - MAX_LOG_ITEMS)
    visible = items[hidden:]
    preview_ids = {index for index, item in enumerate(visible) if item["kind"] == "file"}
    preview_ids = set(sorted(preview_ids)[-PREVIEWED_FILES:])
    rows: list[str] = []
    if hidden:
        rows.append(f'<div class="aogi-text">… {hidden} langkah sebelumnya</div>')
    for index, item in enumerate(visible):
        kind = item["kind"]
        if kind == "text":
            rows.append(f'<div class="aogi-text">{escape(item["text"])}</div>')
        elif kind == "step":
            rows.append(f'<div class="aogi-step {item["status"]}"><span class="aogi-mark"></span><span>{escape(item["text"])}</span></div>')
        else:
            rows.append(
                f'<div class="aogi-step file {item["status"]}"><span class="aogi-mark"></span>'
                f'<span class="aogi-verb">{escape(item["verb"])}</span><code>{escape(item["path"])}</code></div>'
            )
            lines = _file_preview(project_id, item.get("task_id"), item["path"]) if index in preview_ids else None
            if lines:
                body = "".join(f'<div class="l"><b>+</b>{escape(line) or "&nbsp;"}</div>' for line in lines)
                rows.append(f'<div class="aogi-code">{body}</div>')
    return f'<div class="aogi-log">{"".join(rows)}</div>'
