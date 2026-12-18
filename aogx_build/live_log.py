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
LOADING_VIDEO_PATH = ROOT / "assets" / "loading-anim.mp4"
LOADING_POSTER_PATH = ROOT / "assets" / "loading-poster.png"

AGENT_LABELS = {
    "project_manager": "Project Manager",
    "researcher": "Researcher",
    "architect": "Architect",
    "developer": "Developer",
    "integration": "Integration",
    "code_reviewer": "Code Reviewer",
    "testing_engineer": "Code Analyst",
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
    "testing_engineer": "Analyzing",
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
def _loading_video_uri() -> str:
    data = base64.b64encode(LOADING_VIDEO_PATH.read_bytes()).decode("ascii")
    return f"data:video/mp4;base64,{data}"


@lru_cache(maxsize=1)
def _loading_poster_uri() -> str:
    data = base64.b64encode(LOADING_POSTER_PATH.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{data}"


def humanize(value: str | None) -> str:
    return str(value or "").replace("_", " ").strip().capitalize()


def agent_label(agent: str | None) -> str:
    return AGENT_LABELS.get(agent or "", humanize(agent) or "Agent")


def verb_for(agent: str | None) -> str:
    return AGENT_VERBS.get(agent or "", "Thinking")


def loader_html(verb: str = "Thinking", detail: str = "") -> str:
    """Video loading (orb bercahaya) + teks dengan glow berjalan.

    Latar hitam video dihilangkan lewat ``mix-blend-mode: screen`` — piksel
    hitam murni menyatu sempurna dengan tema gelap, sehingga yang tampak hanya
    orb bercahayanya. Poster transparan (alpha asli) dipakai sebagai ``poster``
    dan sebagai pengganti diam saat ``prefers-reduced-motion`` aktif.
    """
    dots = "".join(f'<i style="animation-delay:{index * 0.2}s">.</i>' for index in range(3))
    extra = f'<span class="aogi-detail">{escape(detail)}</span>' if detail else ""
    video = (
        '<video class="aogi-loader-video" autoplay muted loop playsinline '
        f'poster="{_loading_poster_uri()}" aria-hidden="true">'
        f'<source src="{_loading_video_uri()}" type="video/mp4"></video>'
    )
    still = f'<img class="aogi-loader-still" src="{_loading_poster_uri()}" alt="">'
    return (
        '<div class="aogi-loader" role="status" aria-live="polite">'
        f'<span class="aogi-loader-media">{video}{still}</span>'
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
GROUP_PATTERN = re.compile(r"^(.+?) mulai: (.+)$")
ACTIVE_STATUSES = {"running", "paused"}

# Badge inisial per agent (konsisten dengan dashboard) untuk kepala section log.
AGENT_INITIALS = {
    "Project Manager": "PM",
    "Researcher": "RS",
    "Architect": "AR",
    "Developer": "DEV",
    "Integration": "INT",
    "Code Reviewer": "REV",
    "Code Analyst": "ANA",
    "Debugging": "DBG",
    "Release Manager": "REL",
}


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


# Ikon aksi (line-style, monokrom) sesuai daftar ikon yang disetujui pengguna.
_SVG_ATTRS = 'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"'
ICONS: dict[str, str] = {
    "read": f'<svg {_SVG_ATTRS}><path d="M14 3v5h5"/><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9l5 5v13a2 2 0 0 1-2 2Z"/><path d="M8 13h6"/><path d="M8 17h4"/></svg>',
    "analyze": f'<svg {_SVG_ATTRS}><circle cx="11" cy="11" r="7"/><path d="m20.5 20.5-4.2-4.2"/></svg>',
    "create": f'<svg {_SVG_ATTRS}><path d="M14 3v5h5"/><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9l5 5v13a2 2 0 0 1-2 2Z"/><path d="M12 11v6"/><path d="M9 14h6"/></svg>',
    "edit": f'<svg {_SVG_ATTRS}><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>',
    "compare": f'<svg {_SVG_ATTRS}><circle cx="5.5" cy="6.5" r="2.5"/><circle cx="18.5" cy="17.5" r="2.5"/><path d="M12 6.5h4a2 2 0 0 1 2 2v6"/><path d="M12 17.5H8a2 2 0 0 1-2-2v-6"/></svg>',
    "validate": f'<svg {_SVG_ATTRS}><circle cx="12" cy="12" r="9"/><path d="m8.2 12.4 2.6 2.6 5-5.4"/></svg>',
    "fix": f'<svg {_SVG_ATTRS}><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/></svg>',
}
ICON_LABELS: dict[str, str] = {
    "read": "Membaca file",
    "analyze": "Menganalisis file",
    "create": "Membuat file",
    "edit": "Mengedit file",
    "compare": "Membandingkan kode",
    "validate": "Memvalidasi kode",
    "fix": "Memperbaiki bug",
}


def _section_icon(title: str) -> tuple[str, str] | None:
    """Petakan judul section (Lead · Tugas) ke ikon aksi yang sesuai."""
    task = title.split(" · ", 1)[-1].lower()
    rules = [
        ("regression testing", "validate"),
        ("regression review", "analyze"),
        ("develop", "create"),
        ("research", "read"),
        ("integration", "compare"),
        ("debugging", "fix"),
        ("testing", "validate"),
        ("review", "analyze"),
        ("release", "validate"),
        ("project specification", "analyze"),
        ("architecture", "analyze"),
    ]
    for prefix, key in rules:
        if task.startswith(prefix):
            return key, ICON_LABELS[key]
    return None


def _section_state(rows: list[tuple[str, str]]) -> str:
    statuses = {status for _, status in rows}
    if "error" in statuses:
        return "error"
    if "warn" in statuses:
        return "warn"
    return "ok"


def _initials(label: str) -> str:
    if label in AGENT_INITIALS:
        return AGENT_INITIALS[label]
    parts = [part for part in re.split(r"[\s·]+", label) if part]
    return "".join(part[0] for part in parts[:3]).upper() or "AI"


def render_log_html(
    project_id: str,
    items: list[dict[str, Any]] | None = None,
    fresh_from: int | None = None,
    animate: str = "reveal",
) -> str:
    """Render log sebagai section berkelompok ala editor AI.

    ``fresh_from``: indeks item absolut; baris dengan indeks >= nilai itu mendapat
    kelas ``new`` dan tampil dengan animasi fade-blur (baris lama tidak berkedip).
    ``animate``: ``reveal`` (entrance bertahap saat pertama muncul) atau ``static``
    (tanpa animasi kontainer — dipakai saat konten tidak berubah agar tidak berulang).
    """
    items = build_log(project_id) if items is None else items
    hidden = max(0, len(items) - MAX_LOG_ITEMS)
    visible = items[hidden:]
    preview_ids = {index for index, item in enumerate(visible) if item["kind"] == "file"}
    preview_ids = set(sorted(preview_ids)[-PREVIEWED_FILES:])
    project_row = db.fetch_one("SELECT status FROM projects WHERE id = ?", (project_id,))
    project_active = bool(project_row and project_row["status"] in ACTIVE_STATUSES)

    sections: list[dict[str, Any]] = [{"title": None, "lead": None, "rows": []}]
    for index, item in enumerate(visible):
        absolute = hidden + index
        is_new = fresh_from is not None and absolute >= fresh_from
        kind = item["kind"]
        status = item.get("status", "ok")
        if kind == "text":
            match = GROUP_PATTERN.match(item["text"])
            if match:
                sections.append({"title": f"{match.group(1)} · {match.group(2)}", "lead": match.group(1), "rows": []})
                continue
            cls = "aogi-text new" if is_new else "aogi-text"
            sections[-1]["rows"].append((f'<div class="{cls}">{escape(item["text"])}</div>', status))
        elif kind == "step":
            cls = f"aogi-step {status}" + (" new" if is_new else "")
            row = f'<div class="{cls}"><span class="aogi-mark"></span><span>{escape(item["text"])}</span></div>'
            sections[-1]["rows"].append((row, status))
        else:
            cls = f"aogi-step file {status}" + (" new" if is_new else "")
            file_icon = "edit" if item["verb"] == "Edited" else "create"
            row = (
                f'<div class="{cls}"><span class="aogi-mark"></span>'
                f'<span class="aogi-file-icon" title="{escape(ICON_LABELS[file_icon])}">{ICONS[file_icon]}</span>'
                f'<code>{escape(item["path"])}</code></div>'
            )
            sections[-1]["rows"].append((row, status))
            lines = _file_preview(project_id, item.get("task_id"), item["path"]) if index in preview_ids else None
            if lines:
                body = "".join(f'<div class="l"><b>+</b>{escape(line) or "&nbsp;"}</div>' for line in lines)
                sections[-1]["rows"].append((f'<div class="aogi-code">{body}</div>', status))

    blocks: list[str] = []
    if hidden:
        blocks.append(f'<div class="aogi-text">… {hidden} langkah sebelumnya</div>')
    last_section = next((sec for sec in reversed(sections) if sec["title"] is not None and sec["rows"]), None)
    group_index = 0
    for section in sections:
        rows = section["rows"]
        if section["title"] is None:
            if rows:
                blocks.append(f'<div class="aogi-intro">{"".join(html for html, _ in rows)}</div>')
            continue
        state = _section_state(rows)
        if state == "ok" and project_active and section is last_section:
            state = "run"
        delay = min(group_index * 0.07, 0.7)
        group_index += 1
        body = f'<div class="aogi-group-body">{"".join(html for html, _ in rows)}</div>' if rows else ""
        mapped = _section_icon(section["title"])
        if mapped:
            icon_key, icon_label = mapped
            avatar = f'<span class="aogi-avatar icon" title="{escape(icon_label)}">{ICONS[icon_key]}</span>'
        else:
            initials = _initials(section["lead"] or "")
            avatar = f'<span class="aogi-avatar">{escape(initials)}</span>'
        blocks.append(
            f'<details class="aogi-group {state}" open style="animation-delay:{delay:.2f}s">'
            f"<summary>{avatar}"
            f'<span class="aogi-group-title">{escape(section["title"])}</span>'
            f'<span class="aogi-group-state {state}"></span></summary>'
            f"{body}</details>"
        )
    return f'<div class="aogi-log {escape(animate)}">{"".join(blocks)}</div>'
