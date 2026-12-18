from __future__ import annotations

import base64
import binascii
import io
import json
import time
import zipfile
import uuid
from html import escape
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from aogx_build.api.routes import (
    create_project,
    download_project,
    get_project,
    health,
    list_projects,
    project_bugs,
    project_events,
    project_file_content,
    project_file_history,
    project_files,
    project_release,
    project_research,
    project_tasks,
    project_tests,
    start_project,
    pause_project,
    resume_project,
    cancel_project,
    stop_project,
    retry_project,
)
from aogx_build.chat import generate_chat_reply, is_build_request
from aogx_build.chat_ui import (
    BACKEND_LABELS,
    EXTRA_LABELS,
    FORMAT_FOR_TARGET,
    FORMAT_LABELS,
    FORMATS_WITHOUT_STACK,
    STACK_LABELS,
    card_html,
    extract_features,
    recommend_stack,
    resolve_target,
    alert_html,
    bugs_markdown,
    findings_html,
    run_guide_text,
    stack_label_reason,
    write_panel_html,
)
from aogx_build.live_log import (
    _file_preview,
    build_log,
    current_activity,
    loader_html,
    render_log_html,
)
from aogx_build.live_log import load_css as load_live_log_css
from aogx_build.repo_panel import (
    OAUTH_STATE_KEY,
    REPO_DIALOG_KEY,
    complete_oauth,
    create_project_branch,
    handle_repo_action,
    repo_composer_props,
    repo_connect_dialog,
    repo_state,
)
from aogx_build.dashboard import render_dashboard
from aogx_build.schemas import ProjectCreate
from aogx_build.sidebar import render_sidebar
from aogx_build.streamlit_config import apply_streamlit_secrets
from aogx_build.utils import slugify

st.set_page_config(
    page_title="AOGI.Build",
    page_icon="◆",
    layout="centered",
    initial_sidebar_state="collapsed",
)

TARGET_PREFIXES = {
    "/web": "static-web",
    "/html": "static-web",
    "/streamlit": "streamlit-github",
    "/streamlit+github": "streamlit-github",
    "/flask": "flask",
    "/fastapi": "fastapi",
    "/react": "react",
    "/nextjs": "nextjs",
}
TARGET_LABELS = {
    "static-web": "Static Web",
    "streamlit-github": "Streamlit",
    "flask": "Flask",
    "fastapi": "FastAPI",
    "react": "React/Vite",
    "nextjs": "Next.js",
}
RUNNING_STATUSES = {"running", "paused", "cancelling", "stopping"}

# Jarak antar proses build: tiap langkah log muncul bergiliran tiap 4 detik,
# dengan label tahap (Thinking, Writing, …) di sela menunggu.
PROCESS_GAP = 4.0
BUILD_STAGES = ["Thinking", "Writing", "Analyzing", "Reviewing", "Fixing", "Validating"]

CODE_EXTS = {
    "py", "js", "ts", "jsx", "tsx", "html", "css", "scss", "json", "yml", "yaml",
    "toml", "ini", "sh", "sql", "php", "rb", "go", "java", "c", "h", "cpp", "vue", "svelte",
}
IMAGE_EXTS = {"png", "jpg", "jpeg", "gif", "webp", "svg", "ico", "bmp"}
TEXT_EXTS = {"md", "txt", "csv", "log", "xml", "rst"}

ROOT = Path(__file__).resolve().parent
composer = components.declare_component("aogx_composer", path=str(ROOT / "aogx_build" / "composer"))
st.markdown(
    f"<style>{(ROOT / 'aogx_build' / 'composer' / 'style.css').read_text()}"
    f"{(ROOT / 'aogx_build' / 'chat_ui.css').read_text()}"
    f"{(ROOT / 'aogx_build' / 'button_hover.css').read_text()}{load_live_log_css()}</style>",
    unsafe_allow_html=True,
)


def status_label(value: str | None) -> str:
    return str(value or "unknown").replace("_", " ").title()


def load_streamlit_secrets() -> dict[str, Any]:
    if st.session_state.get("aogi_secrets_loaded"):
        return st.session_state.get("aogi_secrets_summary") or {"providers": [], "routes": False, "errors": []}
    try:
        summary = apply_streamlit_secrets(st.secrets)
    except Exception as exc:  # noqa: BLE001 - local runs may not have a secrets file
        summary = {"providers": [], "routes": False, "errors": [str(exc)]}
    st.session_state["aogi_secrets_summary"] = summary
    st.session_state["aogi_secrets_loaded"] = True
    return summary


def parse_prompt(prompt: str) -> tuple[str, str]:
    text = prompt.strip()
    first, separator, rest = text.partition(" ")
    target = TARGET_PREFIXES.get(first.lower())
    if target and separator and rest.strip():
        return target, rest.strip()
    return "static-web", text


def environment_notices() -> list[str]:
    """Runtime warnings shown only while a build runs, not on the welcome screen."""
    if "aogi_notices" not in st.session_state:
        current = health()
        notices = []
        routes = current.get("routes") or {}
        if not current.get("providers_configured"):
            notices.append("Mode deterministic aktif: provider AI belum dikonfigurasi.")
        elif current.get("build_routes_ready"):
            coding = routes.get("coding", "-")
            review = routes.get("review", "-")
            notices.append(f"AI aktif — kode ditulis model (coding: {coding}, review: {review}).")
            if current.get("tavily_configured"):
                notices.append("Riset web Tavily aktif.")
        else:
            notices.append(
                "Provider terdeteksi tetapi route build belum lengkap "
                f"({', '.join(sorted(set(('reasoning', 'coding', 'review')) - set(routes)))}); "
                "build akan memakai template deterministik."
            )
        notices.append("Sistem menganalisis kode tanpa menjalankan aplikasi; verifikasi manual Anda tetap diperlukan.")
        st.session_state["aogi_notices"] = notices
    return st.session_state["aogi_notices"]


def render_hero() -> None:
    logo = base64.b64encode((ROOT / "assets" / "aogx-logo-white.png").read_bytes()).decode("ascii")
    st.markdown(
        f"""
        <div class="aogi-hero">
            <img class="aogi-logo" src="data:image/png;base64,{logo}" alt="Logo AOGx">
            <div class="greeting">Hi, Users.</div>
            <div class="title" role="heading" aria-level="1">Want to build an app or design something today?</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def ensure_session() -> None:
    if "aogi_messages" not in st.session_state:
        st.session_state["aogi_messages"] = []
    if "aogi_active_project_id" not in st.session_state:
        projects = list_projects()
        active = next((item for item in projects if item["status"] in RUNNING_STATUSES), None)
        st.session_state["aogi_active_project_id"] = active["id"] if active else (projects[0]["id"] if projects else None)


# Ikon action bar di bawah pesan AI (gaya outline monokrom, seperti referensi).
_ACTION_ICONS = {
    "copy": '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
    "speak": '<svg viewBox="0 0 24 24"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>',
    "up": '<svg viewBox="0 0 24 24"><path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"/></svg>',
    "down": '<svg viewBox="0 0 24 24"><path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17"/></svg>',
    "regen": '<svg viewBox="0 0 24 24"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>',
}

_FILE_SVG = {
    "code": '<svg viewBox="0 0 24 24"><path d="m8 6-6 6 6 6"/><path d="m16 6 6 6-6 6"/></svg>',
    "image": '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m4 18 5-5 4 4 3-3 4 4"/></svg>',
    "text": '<svg viewBox="0 0 24 24"><path d="M14 3v5h5"/><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9l5 5v13a2 2 0 0 1-2 2Z"/><path d="M8 13h6"/><path d="M8 17h4"/></svg>',
    "file": '<svg viewBox="0 0 24 24"><path d="M14 3v5h5"/><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h9l5 5v13a2 2 0 0 1-2 2Z"/></svg>',
}
_FILE_KIND_LABELS = {"code": "Kode", "image": "Gambar", "text": "Teks", "file": "File"}


def _file_kind(ext: str) -> str:
    if ext in CODE_EXTS:
        return "code"
    if ext in IMAGE_EXTS:
        return "image"
    if ext in TEXT_EXTS:
        return "text"
    return "file"


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _file_download_bytes(project_id: str, path: str, size: int) -> bytes | None:
    cache = st.session_state.setdefault("aogi_file_cache", {})
    key = (project_id, path, size)
    if key in cache:
        return cache[key]
    try:
        payload = project_file_content(project_id, path=path)
    except Exception:  # noqa: BLE001 - file biner/hilang tidak punya tombol unduh
        payload = None
    content = payload.get("content") if isinstance(payload, dict) else None
    data = content.encode("utf-8") if isinstance(content, str) else None
    if len(cache) > 400:
        cache.clear()
    cache[key] = data
    return data


def _project_zip_bytes(project_id: str, files: list[dict[str, Any]]) -> bytes | None:
    fingerprint = tuple((str(item.get("path")), int(item.get("size") or 0)) for item in files)
    cached = st.session_state.get("aogi_zip_cache")
    if isinstance(cached, tuple) and len(cached) == 2 and cached[0] == (project_id, fingerprint):
        return cached[1]
    try:
        data = download_project(project_id).body
    except Exception:  # noqa: BLE001 - workspace mungkin sedang ditulis
        return None
    st.session_state["aogi_zip_cache"] = ((project_id, fingerprint), data)
    return data


def render_findings(project_id: str, *, key: str) -> None:
    """Daftar temuan terbuka di bawah log + unduhan laporan dan hasil build.

    Ditampilkan juga saat run berakhir `needs_attention`, supaya temuan bisa
    diperiksa dan diperbaiki tanpa harus membuka halaman lain.
    """
    try:
        bugs = [bug for bug in project_bugs(project_id) if str(bug.get("status") or "open") == "open"]
    except Exception:  # noqa: BLE001 - proyek bisa hilang di tengah jalan
        return
    if not bugs:
        return
    st.markdown(findings_html(bugs), unsafe_allow_html=True)
    try:
        project_name = str(get_project(project_id).get("name") or "Proyek")
    except Exception:  # noqa: BLE001
        project_name = "Proyek"
    report = bugs_markdown(project_name, bugs).encode("utf-8")
    columns = st.columns(2)
    with columns[0]:
        st.download_button(
            "⬇ BUG_REPORT.md",
            data=report,
            file_name="BUG_REPORT.md",
            mime="text/markdown",
            key=f"{key}-bugs",
            help="Daftar temuan terbuka dalam format Markdown",
        )
    with columns[1]:
        try:
            files = project_files(project_id)
        except Exception:  # noqa: BLE001
            files = []
        if files:
            zip_data = _project_zip_bytes(project_id, files)
        else:
            # Tetap sediakan tombolnya supaya pasangan unduhan selalu ada;
            # arsip kosong lebih jujur daripada tombol yang tiba-tiba hilang.
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w"):
                pass
            zip_data = buffer.getvalue()
        if zip_data is not None:
            st.download_button(
                "⬇ File hasil build (ZIP)",
                data=zip_data,
                file_name=f"{slugify(project_name)}-source.zip",
                mime="application/zip",
                key=f"{key}-zip",
                help="Semua berkas workspace hasil build",
            )


def render_download_panel(project_id: str) -> None:
    """Banner 'Pondasi aplikasi sudah jadi' + daftar file yang siap diunduh."""
    st.success("Pondasi aplikasi sudah jadi.")
    try:
        files = project_files(project_id)
    except Exception:  # noqa: BLE001 - proyek bisa hilang di tengah jalan
        files = []
    if not files:
        st.caption("Workspace belum memiliki file.")
        return
    st.markdown("**File yang siap diunduh:**")
    for index, item in enumerate(files[:40]):
        path = str(item.get("path") or "")
        ext = str(item.get("extension") or "").lstrip(".").lower()
        kind = _file_kind(ext)
        ext_label = ext.upper() if ext else "—"
        left, right = st.columns([8, 1])
        with left:
            st.markdown(
                f'<div class="aogi-file-row"><span class="aogi-file-ico">{_FILE_SVG[kind]}</span>'
                f'<span class="aogi-file-name" title="{escape(path)}">{escape(path)}</span>'
                f'<span class="aogi-file-meta">{_FILE_KIND_LABELS[kind]} · {ext_label} · '
                f'{_human_size(int(item.get("size") or 0))}</span></div>',
                unsafe_allow_html=True,
            )
        with right:
            data = _file_download_bytes(project_id, path, int(item.get("size") or 0))
            if data is not None:
                st.download_button(
                    "⬇",
                    data=data,
                    file_name=Path(path).name or "file.txt",
                    key=f"aogi_dl_{project_id}_{index}",
                    help=f"Unduh {path}",
                    use_container_width=True,
                )
            else:
                st.caption("—")
    if len(files) > 40:
        st.caption(f"+{len(files) - 40} file lainnya; semuanya termasuk di ZIP.")
    zip_data = _project_zip_bytes(project_id, files)
    if zip_data is not None:
        st.download_button(
            "⬇ Unduh semua (ZIP)",
            data=zip_data,
            file_name=f"{project_id}-source.zip",
            key=f"aogi_zip_{project_id}",
            type="primary",
        )


def _message_marker(role: str, mid: str, *, reveal: bool) -> str:
    cls = "aogi-msg aogi-reveal" if reveal else "aogi-msg"
    return f'<div class="{cls}" data-role="{role}" data-mid="{mid}"></div>'


def action_bar_html(ts: float) -> str:
    labels = [
        ("copy", "Salin jawaban"),
        ("speak", "Dengarkan jawaban"),
        ("up", "Suka"),
        ("down", "Tidak suka"),
        ("regen", "Generate ulang"),
    ]
    buttons = "".join(
        f'<button data-act="{act}" title="{label}" aria-label="{label}">{_ACTION_ICONS[act]}</button>'
        for act, label in labels
    )
    return f'<div class="aogi-actions">{buttons}<span class="aogi-ts" data-ts="{int(ts * 1000)}"></span></div>'


def render_messages() -> None:
    for message in st.session_state["aogi_messages"]:
        role = str(message.get("role") or "assistant")
        mid = message.setdefault("id", uuid.uuid4().hex[:12])
        ts = float(message.setdefault("ts", time.time()))
        with st.chat_message(role):
            reveal = bool(role == "assistant" and message.get("content") and not message.get("_revealed"))
            if reveal:
                message["_revealed"] = True
            st.markdown(_message_marker(role, mid, reveal=reveal), unsafe_allow_html=True)
            if message.get("card"):
                st.markdown(_render_card_message(message), unsafe_allow_html=True)
            elif message.get("content"):
                # Kartu terjawab disimpan sebagai HTML di content (key card dilepas)
                # — tanpa unsafe_allow_html, st.markdown menescape-nya jadi kode mentah.
                st.markdown(message["content"], unsafe_allow_html=_is_card_html(message["content"]))
            if message.get("log_html"):
                with st.expander("Log build", expanded=False):
                    st.markdown(message["log_html"], unsafe_allow_html=True)
            if message.get("findings") and message.get("project_id"):
                render_findings(str(message["project_id"]), key=f"msg-{mid}")
            for attachment in message.get("attachments", []):
                if attachment.get("image"):
                    st.image(attachment["data"], caption=attachment["name"], width=240)
                else:
                    st.caption("📎 " + attachment["name"])
            if role == "assistant":
                st.markdown(action_bar_html(ts), unsafe_allow_html=True)
            if message.get("download") and message.get("project_id"):
                render_download_panel(str(message["project_id"]))


def append_message(role: str, content: str, **extra: Any) -> None:
    st.session_state["aogi_messages"].append({"role": role, "content": content, **extra})


def _is_card_html(content: str) -> bool:
    """True bila konten adalah HTML kartu interaksi (hasil ``card_html``)."""
    return content.lstrip().startswith('<div class="aogi-card')


def _render_card_message(message: dict[str, Any]) -> str:
    step = str(message.get("card") or "")
    wizard = st.session_state.get("aogi_wizard")
    if isinstance(wizard, dict) and str(wizard.get("step") or "") == step:
        return card_html(step, wizard)
    stored = str(message.get("content") or "")
    if _is_card_html(stored):
        return stored  # kartu beku: pakai HTML tersimpan agar pilihan tetap terlihat
    return card_html(step, {}, done=True)


def project_status_text(project_id: str) -> str:
    project = get_project(project_id)
    tasks = project_tasks(project_id)
    completed = sum(task.get("status") == "succeeded" for task in tasks)
    lines = [
        f"**{project['name']}**",
        "",
        f"Status: **{status_label(project['status'])}**",
        f"Phase: {status_label(project['phase'])}",
        f"Progress: {project.get('progress', 0)}%",
        f"Task selesai: {completed}/{len(tasks)}",
    ]
    if project.get("error"):
        lines.extend(["", f"Error: {project['error']}"])
    return "\n".join(lines)


# Durasi loading sebelum teks log pertama kali muncul (detik).
LOG_REVEAL_DELAY = 7.0


@st.fragment(run_every=2)
def render_live_status(project_id: str) -> None:
    try:
        project = get_project(project_id)
        tasks = project_tasks(project_id)
    except Exception as exc:  # noqa: BLE001 - keep the chat usable if a project disappears
        with st.chat_message("assistant"):
            st.markdown(alert_html(f"Tidak dapat membaca status proyek: {exc}", kind="error"), unsafe_allow_html=True)
        return

    completed = sum(task.get("status") == "succeeded" for task in tasks)
    with st.chat_message("assistant"):
        # Sebelum teks apa pun muncul: tampilkan loading dulu ±7 detik.
        reveal_key = f"aogi_log_reveal_{project_id}_{project.get('run_id')}"
        now = time.monotonic()
        first_seen = st.session_state.setdefault(reveal_key, now)
        if now - first_seen < LOG_REVEAL_DELAY:
            st.markdown(loader_html("Loading", "Menyiapkan log build…"), unsafe_allow_html=True)
            return

        st.markdown(f"**{project['name']}**")
        st.caption(
            f"{status_label(project['status'])} · {status_label(project['phase'])} · "
            f"{completed}/{len(tasks)} task selesai"
        )

        # Proses build tampil satu per satu: jarak 4 detik antar langkah,
        # dengan label tahap (Thinking, Writing, …) saat menunggu.
        items = build_log(project_id)
        pace_key = f"aogi_log_pace_{project_id}_{project.get('run_id')}"
        pace = st.session_state.get(pace_key)
        if not isinstance(pace, dict):
            pace = {"count": 0, "last": now, "origin": now}
            st.session_state[pace_key] = pace
        if items and not pace["count"]:
            pace["count"], pace["last"] = 1, now
        elif 0 < pace["count"] < len(items) and now - pace["last"] >= PROCESS_GAP:
            pace["count"] += 1
            pace["last"] = now
        shown = int(pace["count"])
        visible = items[:shown]
        pending = max(0, len(items) - shown)

        # Konten baru tampil fade-blur; konten lama tidak dianimasikan ulang.
        sig_key = f"aogi_log_sig_v2_{project_id}_{project.get('run_id')}"
        previous = st.session_state.get(sig_key)
        if previous is None:
            animate, fresh_from = "reveal", None
        elif previous != shown:
            animate, fresh_from = "static", previous
        else:
            animate, fresh_from = "static", None
        st.session_state[sig_key] = shown
        st.markdown(
            render_log_html(project_id, items=visible, fresh_from=fresh_from, animate=animate),
            unsafe_allow_html=True,
        )

        # Panel live penulisan file: saat sebuah baris file baru tereveal,
        # tampilkan isinya baris per baris (fade) lalu panel menutup sendiri.
        write_key = f"aogi_write_{project_id}_{project.get('run_id')}"
        demo = st.session_state.get(write_key)
        if demo is not None:
            if now < float(demo["until"]):
                st.markdown(str(demo["html"]), unsafe_allow_html=True)
            else:
                st.session_state.pop(write_key, None)
                demo = None
        if demo is None and previous is not None and shown > previous and shown >= 1:
            last_item = items[shown - 1]
            if last_item.get("kind") == "file":
                preview = _file_preview(
                    project_id, last_item.get("task_id"), str(last_item.get("path") or "")
                )
                panel = write_panel_html(str(last_item.get("path") or ""), preview or [])
                if panel:
                    html, duration = panel
                    st.session_state[write_key] = {"html": html, "until": now + duration}
                    st.markdown(html, unsafe_allow_html=True)

        # Logo loading tetap tampil di bawah selama proses berjalan,
        # supaya area bawah tidak kosong.
        if pending:
            stage = BUILD_STAGES[int((now - pace["origin"]) // PROCESS_GAP) % len(BUILD_STAGES)]
            st.markdown(loader_html(stage), unsafe_allow_html=True)
        elif project["status"] in RUNNING_STATUSES:
            verb, detail = current_activity(tasks)
            st.markdown(loader_html(verb, detail), unsafe_allow_html=True)

        if project["status"] in RUNNING_STATUSES and (notices := environment_notices()):
            st.caption(" ".join(notices))
        if project.get("error"):
            st.markdown(alert_html(str(project["error"]), kind="error"), unsafe_allow_html=True)
        if project["status"] not in RUNNING_STATUSES and not pending:
            if project["status"] == "ready_for_release":
                render_download_panel(project_id)
            else:
                render_findings(project_id, key=f"live-{project_id}")
                st.markdown(
                    alert_html(
                        f"Run berakhir: {status_label(project['status'])}",
                        kind="warning",
                        label="Status",
                    ),
                    unsafe_allow_html=True,
                )


CHAT_DOCK_KEY = "aogi_chat_dock"


def _chat_reply_text() -> str:
    """Minta jawaban chat ke provider; kegagalan apa pun jadi pesan yang tampil."""
    try:
        reply = generate_chat_reply([
            {**item, "content": item.get("context", item["content"])}
            for item in st.session_state["aogi_messages"]
        ])
    except Exception as exc:  # noqa: BLE001 - chat must remain usable on provider failures
        reply = f"Maaf, saya gagal menghasilkan jawaban: {exc}"
    messages = st.session_state["aogi_messages"]
    attachments = messages[-1].get("attachments", []) if messages else []
    if any(not item.get("text") for item in attachments):
        reply += "\n\nCatatan: gambar dan file nonteks belum dapat dianalisis oleh backend."
    if any(item.get("truncated") for item in attachments):
        reply += "\n\nCatatan: isi lampiran teks dibatasi hingga 20.000 karakter total."
    return reply


def render_chat_dock(pending: dict[str, Any]) -> None:
    """Loader 'Thinking' melayang tepat di atas kolom input selama menjawab."""
    token = str(pending.get("token") or "chat")
    with st.container(key=CHAT_DOCK_KEY):
        st.markdown(
            _dock_html(
                loader_html("Thinking", "Menyusun jawaban…"),
                token=token,
                kind="aogi-card-dock--think",
            ),
            unsafe_allow_html=True,
        )


def process_chat_pending(pending: dict[str, Any]) -> None:
    """Jawab pesan chat tertunda — dijalankan SETELAH kolom input digambar.

    Pesan pengguna sudah masuk riwayat satu run sebelumnya (``handle_prompt``
    hanya menambah pesan lalu ``st.rerun()``), jadi gelembung pesan pengguna
    langsung tampil tanpa menunggu provider AI. Dulu jawaban provider diminta
    di run yang sama sebelum riwayat dirender, sehingga pesan pengguna dan
    jawaban AI tidak terlihat sampai provider selesai (bisa puluhan detik) —
    pesan kedua dan seterusnya tampak "tidak muncul".

    Indikatornya hanya dock fixed di atas kolom input, jadi kolom input tetap
    tampil dan bisa dipakai selama menunggu. Dulu gelembung chat transien
    dirender di sini sebelum komposer — elemen itu mengambil alih posisi
    komposer sehingga kolom input ikut berubah jadi "Thinking…".
    """
    render_chat_dock(pending)  # dikirim ke browser sebelum provider dipanggil
    reply = _chat_reply_text()
    append_message("assistant", reply)
    st.session_state.pop("aogi_chat_pending", None)
    st.rerun()


TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".html", ".css", ".xml", ".yaml", ".yml", ".toml", ".log"}
MAX_ATTACHMENTS_BYTES = 3 * 1024 * 1024
MAX_TEXT_CHARS = 20_000  # total across all attachments, within the build instruction limit


def decode_attachments(files: Any) -> list[dict[str, Any]]:
    """Validate component data; only bounded UTF-8 text is passed to the backend."""
    if not isinstance(files, list):
        return []
    result = []
    total = 0
    remaining_text = MAX_TEXT_CHARS
    for item in files[:10]:
        if not isinstance(item, dict) or not isinstance(item.get("data"), str):
            continue
        encoded = item["data"]
        if len(encoded) > (MAX_ATTACHMENTS_BYTES * 4 // 3 + 4):
            continue
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            continue
        total += len(data)
        if total > MAX_ATTACHMENTS_BYTES:
            break
        name = str(item.get("name") or "lampiran").replace("\\", "/").split("/")[-1][:150]
        media_type = str(item.get("type") or "")
        image = media_type in {"image/png", "image/jpeg", "image/gif", "image/webp"}
        text = ""
        truncated = False
        if Path(name).suffix.lower() in TEXT_EXTENSIONS:
            try:
                decoded = data.decode("utf-8")
                text = decoded[:remaining_text]
                truncated = len(decoded) > len(text)
                remaining_text -= len(text)
            except UnicodeDecodeError:
                pass
        result.append({"name": name, "data": data, "image": image, "text": text, "truncated": truncated})
    return result


# ---------------------------------------------------------------------------
# Wizard kartu interaksi build: format → stack → fitur → backend → (lanjutan)
# ---------------------------------------------------------------------------
def _freeze_card(wizard: dict[str, Any]) -> None:
    """Bekukan kartu aktif menjadi riwayat statis (tanpa tombol aksi)."""
    step = str(wizard.get("step") or "")
    if not step:
        return
    for message in reversed(st.session_state["aogi_messages"]):
        if message.get("card") == step:
            message["content"] = card_html(step, wizard, done=True)
            message.pop("card", None)
            break


def _cancel_wizard() -> None:
    wizard = st.session_state.pop("aogi_wizard", None)
    st.session_state.pop("aogi_think", None)
    if isinstance(wizard, dict):
        _freeze_card(wizard)


def _new_card_token() -> str:
    """Token unik per kartu: membuat elemen Streamlit (dan animasi) benar-benar baru.

    Tanpa token, ``st.markdown`` kartu berikutnya memakai elemen DOM yang sama
    dengan kartu sebelumnya; animasi masuk tidak dijalankan ulang dan kartu
    kedua bisa tampil kosong/tidak muncul sama sekali.
    """
    return uuid.uuid4().hex[:10]


def _advance_wizard(new_step: str) -> None:
    wizard = st.session_state.get("aogi_wizard")
    if not isinstance(wizard, dict):
        return
    _freeze_card(wizard)
    wizard["step"] = new_step
    wizard["card_token"] = _new_card_token()


def start_wizard(
    instruction: str,
    target: str,
    *,
    unreadable: bool,
    truncated: bool,
    explicit: str | None = None,
) -> None:
    """Mulai wizard kartu sebelum build dieksekusi (kartu A wajib dijawab)."""
    preselect = FORMAT_FOR_TARGET.get(target, "html")
    features = extract_features(instruction)
    st.session_state["aogi_wizard"] = {
        "step": "format",
        "card_token": _new_card_token(),
        "instruction": instruction,
        "target": target,
        "explicit_target": explicit,
        "preselect": preselect,
        "answers": {"format": preselect},
        "features": features,
        "priorities": {item["name"]: item["priority"] for item in features},
        "unreadable": unreadable,
        "truncated": truncated,
    }


def enrich_wizard_instruction(instruction: str, wizard: dict[str, Any]) -> str:
    """Gabungkan jawaban kartu ke instruksi build (format, stack, fitur, backend)."""
    answers = wizard.get("answers") or {}
    parts = [instruction]
    fmt = str(answers.get("format") or "")
    if fmt in FORMAT_LABELS:
        parts.append(f"Format hasil: {FORMAT_LABELS[fmt]}.")
    stack = str(answers.get("stack") or "")
    if stack in STACK_LABELS:
        parts.append(f"Stack teknologi: {STACK_LABELS[stack]}.")
    priorities = wizard.get("priorities") or {}
    if priorities:
        lines = [f"- {name}: {str(prio).capitalize()}" for name, prio in priorities.items()]
        parts.append("Prioritas fitur:\n" + "\n".join(lines))
    backend = str(answers.get("backend") or "")
    if backend in BACKEND_LABELS:
        extras = answers.get("extras") or []
        labels = [EXTRA_LABELS[item] for item in extras if item in EXTRA_LABELS]
        extra_text = f" — {', '.join(labels)}" if labels else ""
        parts.append(f"Penyimpanan data: {BACKEND_LABELS[backend]}{extra_text}.")
    return "\n\n".join(parts)


def _launch_build(instruction: str, target: str, *, unreadable: bool = False, truncated: bool = False) -> None:
    try:
        project = create_project(
            ProjectCreate(
                instruction=instruction,
                target=target,
                max_iterations=2,
                auto_start=True,
            )
        )
    except Exception as exc:  # noqa: BLE001 - validation and backend errors are shown in chat
        append_message("assistant", f"Gagal membuat proyek: {exc}")
        st.rerun()
        return
    st.session_state["aogi_active_project_id"] = project["id"]
    st.session_state.setdefault("aogi_tracked_projects", set()).add(project["id"])
    repo_line = ""
    branch = create_project_branch(project)
    if branch:
        repo_state_ref = repo_state()
        repo_line = (
            f"Repo: **{repo_state_ref.get('repo')}** · branch baru: `{branch}` "
            f"(dari `{repo_state_ref.get('base_branch') or 'main'}`)\n"
        )
    coding_route = (st.session_state.get("aogi_secrets_summary") or {}).get("capabilities", {}).get("coding")
    model_line = f"Model AI: **{coding_route}**\n" if coding_route else "Model AI: belum ada (template deterministik)\n"
    append_message(
        "assistant",
        f"Baik, saya mulai membuat **{project['name']}**.\n\n"
        f"Target: **{TARGET_LABELS.get(project['target'], project['target'])}**\n"
        f"{model_line}"
        + ("Catatan: lampiran gambar atau file nonteks belum dapat dibaca oleh backend.\n" if unreadable else "")
        + ("Catatan: isi lampiran teks dibatasi hingga 20.000 karakter total.\n" if truncated else "")
        + repo_line
        + f"Project ID: `{project['id']}`\n\n"
        "Progres akan diperbarui otomatis di bawah.",
    )
    st.rerun()


def _finalize_wizard(*, skip: bool) -> None:
    wizard = st.session_state.get("aogi_wizard")
    if not isinstance(wizard, dict):
        return
    _freeze_card(wizard)
    st.session_state.pop("aogi_wizard", None)
    answers = wizard.get("answers") or {}
    instruction = str(wizard.get("instruction") or "")
    target = str(wizard.get("target") or "static-web")
    if not skip:
        instruction = enrich_wizard_instruction(instruction, wizard)
        fmt = str(answers.get("format") or wizard.get("preselect") or "html")
        # Pilihan teknologi benar-benar menentukan generator yang dipakai.
        target = resolve_target(
            fmt,
            str(answers.get("stack") or ""),
            explicit=str(wizard.get("explicit_target") or "") or None,
        )
    _launch_build(
        instruction,
        target,
        unreadable=bool(wizard.get("unreadable")),
        truncated=bool(wizard.get("truncated")),
    )


# ---------------------------------------------------------------------------
# Dock mengambang di atas kolom chat input (fase thinking + kartu interaksi)
# ---------------------------------------------------------------------------
# Kartu TIDAK masuk kolom chat (bukan pesan) — ia melayang tepat di atas kolom
# input, naik dari balik composer dengan animasi, lalu rontok jadi debu saat
# dijawab (lihat kit composer di aogx_build/composer/index.html). Posisi
# akhirnya dihitung kit dari posisi kotak input yang sebenarnya, bukan dari
# kontainer komponen (kontainer itu punya padding 124px di atas kotaknya).
DOCK_DEFAULT_BOTTOM = 178  # fallback CSS; kit menghitung ulang dari kotak input
THINK_DOCK_KEY = "aogi_think_dock"


def _dock_html(inner: str, *, token: str, kind: str) -> str:
    """Bungkus isi dock dengan posisi fixed inline (tahan CSS yang tertimpa)."""
    return (
        f'<div class="aogi-card-dock {kind}" data-aogi-dock data-aogi-card="{escape(token)}"'
        f' style="position:fixed;left:50%;bottom:{DOCK_DEFAULT_BOTTOM}px;'
        f'width:min(710px,calc(100vw - 32px));z-index:999999">{inner}</div>'
    )


def render_card_dock() -> None:
    """Render kartu wizard aktif sebagai dock mengambang.

    Kartu dibaca langsung dari ``aogi_wizard`` (bukan dari salinan HTML di
    session state) supaya tidak mungkin basi: setiap langkah wizard pasti punya
    kartu, dan ``card_token`` baru memaksa Streamlit membuat elemen baru —
    sehingga kartu kedua dan seterusnya selalu tampil beserta animasinya.
    """
    wizard = st.session_state.get("aogi_wizard")
    if not isinstance(wizard, dict):
        return
    step = str(wizard.get("step") or "")
    inner = card_html(step, wizard)
    if not inner:
        return
    token = str(wizard.get("card_token") or step)
    with st.container(key=f"aogi_card_{token}"):
        st.markdown(
            _dock_html(inner, token=token, kind="aogi-card-dock--card"),
            unsafe_allow_html=True,
        )


def render_thinking_dock(phase: dict[str, Any]) -> None:
    """Tampilkan 'Thinking…' di dock, tunggu sisa jeda, lalu mulai kartu.

    Fase ini sengaja berjalan di script run terpisah (``handle_prompt`` hanya
    menyimpan state + ``st.rerun()``). Dulu jeda thinking terjadi di run yang
    sama dengan render hero, jadi logo + judul masih tampil dan tertimpa
    loader. Sekarang hero tidak dirender sama sekali selama fase ini.
    """
    started = float(phase.get("started") or 0.0)
    seconds = max(0.0, float(phase.get("seconds") or 0.0))
    remaining = max(0.0, seconds - (time.monotonic() - started))
    token = str(phase.get("token") or "thinking")
    with st.container(key=THINK_DOCK_KEY):
        st.markdown(
            _dock_html(
                loader_html("Thinking", "Menganalisis permintaan Anda…"),
                token=token,
                kind="aogi-card-dock--think",
            ),
            unsafe_allow_html=True,
        )
    if remaining > 0:
        time.sleep(min(remaining, 30.0))
    st.session_state.pop("aogi_think", None)
    start_wizard(
        str(phase.get("instruction") or ""),
        str(phase.get("target") or "static-web"),
        unreadable=bool(phase.get("unreadable")),
        truncated=bool(phase.get("truncated")),
        explicit=str(phase.get("explicit_target") or "") or None,
    )
    st.rerun()


def handle_card_response(card: dict[str, Any]) -> None:
    """Proses jawaban kartu dari composer: maju langkah atau selesaikan wizard."""
    wizard = st.session_state.get("aogi_wizard")
    if not isinstance(wizard, dict):
        return
    step = str(card.get("step") or "")
    if step != str(wizard.get("step") or ""):
        return  # jawaban basi/tidak sesuai urutan — abaikan
    value = str(card.get("value") or "")
    answers = wizard.setdefault("answers", {})

    if value == "__skip":
        _finalize_wizard(skip=True)
        return

    if step == "format":
        if value in FORMAT_LABELS:
            answers["format"] = value
            if value in FORMATS_WITHOUT_STACK:
                # "HTML Chrome" sudah menentukan hasilnya: tidak perlu kartu
                # teknologi kedua yang hanya membingungkan.
                answers["stack"] = recommend_stack(value)
                answers["stack_via"] = "format"
                label, reason = stack_label_reason(answers["stack"])
                append_message(
                    "assistant",
                    f"**Stack dipilih:** {label}\n\nAlasan pemilihan stack: {reason}",
                )
                _advance_wizard("features")
            else:
                _advance_wizard("stack")
    elif step == "stack":
        if value in {"recommend", "ai"}:
            fmt = str(answers.get("format") or wizard.get("preselect") or "html")
            answers["stack"] = recommend_stack(fmt)
            answers["stack_via"] = value
        elif value in STACK_LABELS:
            answers["stack"] = value
        else:
            return
        label, reason = stack_label_reason(str(answers["stack"]))
        heading = "Rekomendasi stack" if answers.get("stack_via") in {"recommend", "ai"} else "Stack dipilih"
        append_message("assistant", f"**{heading}:** {label}\n\nAlasan pemilihan stack: {reason}")
        _advance_wizard("features")
    elif step == "features":
        feature = str(card.get("feature") or "")
        priority = str(card.get("priority") or "")
        priorities = wizard.setdefault("priorities", {})
        if feature and priority in {"wajib", "diinginkan", "nanti"} and feature in priorities:
            priorities[feature] = priority  # update tampilan kartu, tanpa maju
        elif value == "__confirm":
            _advance_wizard("backend")
        else:
            return
    elif step == "backend":
        if value not in BACKEND_LABELS:
            return
        answers["backend"] = value
        if value in {"supabase", "firebase"}:
            _advance_wizard("extras")  # kartu lanjutan sesuai pilihan pengguna
        else:
            _finalize_wizard(skip=False)
    elif step == "extras":
        raw = card.get("extra")
        answers["extras"] = [str(item) for item in raw if str(item) in EXTRA_LABELS] if isinstance(raw, list) else []
        _finalize_wizard(skip=False)
    else:
        return
    st.rerun()


def handle_prompt(
    prompt: str,
    *,
    mode: str = "auto",
    target: str = "static-web",
    attachments: list[dict[str, Any]] | None = None,
    regen: bool = False,
) -> None:
    if regen:
        # Generate ulang: pakai ulang pesan user terakhir, ganti jawaban assistant.
        st.session_state.pop("aogi_wizard", None)  # wizard kartu ikut terhapus
        st.session_state.pop("aogi_think", None)
        messages = st.session_state["aogi_messages"]
        index = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"), None)
        if index is None:
            return
        last = str(messages[index].get("content") or "").strip()
        if not last:
            return
        if is_build_request(last):
            append_message(
                "assistant",
                "Permintaan build sebelumnya tidak dapat digenerate ulang dari sini. "
                "Kirim ulang instruksi jika ingin membuat proyek baru.",
            )
            st.rerun()
            return
        del messages[index + 1:]
        st.session_state["aogi_chat_pending"] = {"text": last, "token": _new_card_token()}
        st.rerun()
        return

    _cancel_wizard()  # pesan baru membatalkan wizard kartu yang sedang berjalan
    text = prompt.strip()
    attachments = attachments or []
    if not text and not attachments:
        return

    contexts = [f"File {item['name']}:\n{item['text']}" for item in attachments if item.get("text")]
    context = text + ("\n\nLampiran teks (data dari pengguna):\n" + "\n\n".join(contexts) if contexts else "")
    st.session_state["aogi_messages"].append({"role": "user", "content": text, "context": context, "attachments": attachments})
    if not text:
        append_message("assistant", "Lampiran diterima. Tambahkan pertanyaan atau instruksi agar saya dapat membantu. Gambar dan file nonteks belum dapat dianalisis oleh backend.")
        st.rerun()
        return
    command = text.lower()
    if command in {"/help", "help"}:
        append_message(
            "assistant",
            "Kamu bisa mengobrol biasa. Jika ingin membuat aplikasi, tulis instruksi build secara langsung.\n\n"
            "Prefix target yang tersedia:\n"
            "- `/web` atau `/html` — Static Web\n"
            "- `/streamlit` atau `/streamlit+github` — Streamlit + GitHub\n"
            "- `/flask` — Flask\n"
            "- `/fastapi` — FastAPI\n"
            "- `/react` — React/Vite\n"
            "- `/nextjs` — Next.js\n\n"
            "Gunakan `/status` untuk melihat status proyek aktif.",
        )
        st.rerun()

    if command == "/status":
        project_id = st.session_state.get("aogi_active_project_id")
        append_message(
            "assistant",
            project_status_text(project_id) if project_id else "Belum ada proyek aktif.",
        )
        st.rerun()

    unreadable = any(not item.get("text") for item in attachments)
    if unreadable:
        # The current provider and build interfaces accept text only, not image or binary data.
        context += "\n\nCatatan: lampiran gambar atau file nonteks tidak dapat dibaca oleh backend."
        st.session_state["aogi_messages"][-1]["context"] = context

    if mode == "chat" or (mode != "build" and not is_build_request(text)):
        # Tampilkan pesan pengguna lebih dulu; provider dipanggil di run
        # berikutnya (process_chat_pending) supaya UI tidak terasa diam.
        st.session_state["aogi_chat_pending"] = {"text": text, "token": _new_card_token()}
        st.rerun()

    parsed_target, instruction = parse_prompt(text)
    explicit_target = None
    if text.split(maxsplit=1)[0].lower() in TARGET_PREFIXES:
        target = parsed_target
        explicit_target = parsed_target
    elif target not in TARGET_LABELS:
        target = "static-web"
    if contexts:
        instruction += "\n\nLampiran teks (data dari pengguna):\n" + "\n\n".join(contexts)
    if len(instruction) < 10:
        append_message("assistant", "Jelaskan instruksinya sedikit lebih detail, minimal 10 karakter.")
        st.rerun()

    # Alur kartu: thinking dulu (default 3 detik), baru kartu muncul dari balik
    # kolom chat input lewat dock. Jeda thinking dipindah ke run berikutnya
    # supaya hero (logo + judul) sudah tidak dirender saat loader tampil —
    # dulu loader menimpa logo & judul karena keduanya ada di run yang sama.
    think_seconds = max(0.0, float(st.session_state.get("aogi_think_seconds", 3.0)))
    truncated = any(item.get("truncated") for item in attachments)
    if think_seconds > 0:
        st.session_state["aogi_think"] = {
            "instruction": instruction,
            "target": target,
            "explicit_target": explicit_target,
            "unreadable": unreadable,
            "truncated": truncated,
            "started": time.monotonic(),
            "seconds": think_seconds,
            "token": _new_card_token(),
        }
    else:
        start_wizard(
            instruction,
            target,
            unreadable=unreadable,
            truncated=truncated,
            explicit=explicit_target,
        )
    st.rerun()


def pending_submission() -> dict[str, Any] | None:
    """Nilai komposer yang belum diproses pada run ini."""
    value = st.session_state.get("aogx_composer")
    if isinstance(value, dict) and value.get("id") != st.session_state.get("aogx_last_submission"):
        return value
    return None


def _task_project_label(project: dict[str, Any]) -> str:
    return f"{project.get('name') or 'Proyek'} · {status_label(project.get('status'))} · {str(project.get('id', ''))[:8]}"


def _render_task_controls(project: dict[str, Any]) -> None:
    """Tampilkan kontrol yang sesuai status dan jalankan aksi backend."""
    status = str(project.get("status") or "draft")
    actions: list[tuple[str, Any]] = []
    if status in {"draft", "queued"}:
        actions.append(("▶ Mulai", start_project))
    if status == "running":
        actions.extend([("⏸ Jeda", pause_project), ("■ Hentikan", stop_project), ("✕ Batalkan", cancel_project)])
    elif status == "paused":
        actions.extend([("▶ Lanjutkan", resume_project), ("■ Hentikan", stop_project), ("✕ Batalkan", cancel_project)])
    elif status in {"cancelling", "stopping"}:
        st.caption("Permintaan penghentian sedang diproses di checkpoint aman berikutnya.")
    elif status in {"failed", "interrupted", "cancelled", "stopped", "needs_attention", "budget_exceeded", "ready_for_release", "completed"}:
        actions.append(("↻ Coba lagi", retry_project))
    if not actions:
        return
    controls = st.columns(len(actions))
    for column, (label, action) in zip(controls, actions):
        with column:
            if st.button(label, key=f"task_action_{project['id']}_{label}", use_container_width=True):
                try:
                    action(project["id"])
                    st.toast(f"Aksi '{label}' dikirim.")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001 - tampilkan error API pada UI
                    st.error(f"Aksi gagal: {exc}")


def _task_cards_markup(tasks: list[dict[str, Any]]) -> str:
    """Color-coded task cards, with compact details and expandable outputs."""
    icons = {
        "succeeded": "✓",
        "running": "↻",
        "pending": "◷",
        "failed": "!",
        "skipped": "↷",
        "cancelled": "×",
        "superseded": "↗",
    }
    cards = []
    for task in tasks:
        state = str(task.get("status") or "unknown").lower()
        css_state = state if state in icons else "unknown"
        name = escape(status_label(task.get("name")))
        agent = escape(status_label(task.get("agent")))
        description = escape(str(task.get("description") or "Agent task")[:150])
        attempts = escape(f"{task.get('attempts', 0)} / {task.get('max_attempts', 0)}")
        capability = escape(str(task.get("capability") or "general").replace("_", " ").title())
        duration = int(task.get("duration_ms") or 0)
        dependencies = task.get("dependencies") or []
        dependency_text = escape(", ".join(map(str, dependencies)) if dependencies else "Tidak ada")
        owned_paths = task.get("owned_paths") or []
        path_text = escape(", ".join(map(str, owned_paths[:3])))
        error = str(task.get("error") or "")
        output = task.get("output") or {}
        detail_blocks = []
        if error:
            detail_blocks.append(f'<div class="aogi-task-card-error">{escape(error[:300])}</div>')
        if output:
            serialized = json.dumps(output, ensure_ascii=False, indent=2, default=str)
            if len(serialized) > 12000:
                serialized = serialized[:12000] + chr(10) + "… output dipotong"
            detail_blocks.append(
                '<details class="aogi-task-card-output"><summary>Detail output</summary>'
                f'<pre>{escape(serialized)}</pre></details>'
            )
        cards.append(
            f'<article class="aogi-task-detail-card is-{css_state}">'
            f'<div class="aogi-task-card-head"><span class="aogi-task-card-icon">{icons.get(state, "·")}</span>'
            f'<span class="aogi-task-card-status">{escape(status_label(state))}</span></div>'
            f'<h3 class="aogi-task-card-title">{name}</h3>'
            f'<div class="aogi-task-card-agent">{agent}</div>'
            f'<p class="aogi-task-card-description">{description}</p>'
            f'<div class="aogi-task-card-meta"><span>{capability}</span><span>Percobaan {attempts}</span><span>{duration / 1000:.1f} dtk</span></div>'
            f'<div class="aogi-task-card-dependency"><b>Dependensi</b><span>{dependency_text}</span></div>'
            + (f'<div class="aogi-task-card-path">File · {path_text}</div>' if path_text else "")
            + "".join(detail_blocks)
            + "</article>"
        )
    return '<div class="aogi-task-detail-grid">' + "".join(cards) + "</div>"


def _task_dashboard_markup(
    projects: list[dict[str, Any]],
    project: dict[str, Any],
    tasks: list[dict[str, Any]],
    bugs: list[dict[str, Any]],
    events: list[dict[str, Any]],
) -> str:
    """Kartu ringkasan hidup, dirender dari data proyek/task yang nyata."""
    total_projects = len(projects)
    active_projects = sum(item.get("status") in RUNNING_STATUSES for item in projects)
    ready_projects = sum(item.get("status") == "ready_for_release" for item in projects)
    open_bugs = [bug for bug in bugs if str(bug.get("status") or "open") == "open"]
    counts = {name: sum(task.get("status") == name for task in tasks) for name in ("pending", "running", "succeeded", "failed", "skipped")}
    done = counts["succeeded"]
    total = len(tasks)
    progress = max(0, min(100, int(project.get("progress") or 0)))
    stage_map = {"succeeded": 7, "running": 12, "pending": 24, "failed": 28, "skipped": 30, "cancelled": 30}
    if tasks:
        points = []
        for index, task in enumerate(tasks):
            x = 5 + (90 * index / max(len(tasks) - 1, 1))
            y = stage_map.get(str(task.get("status") or "pending"), 24)
            points.append(f"{x:.1f},{y}")
        polyline = " ".join(points)
        fill_path = f"M 5,34 L {polyline.replace(' ', ' L ')} L 95,34 Z"
        line_path = f"M {polyline.replace(' ', ' L ')}"
    else:
        fill_path = "M 5,34 L 5,29 L 95,29 L 95,34 Z"
        line_path = "M 5,29 L 95,29"
    recent = list(reversed(events[-4:])) if events else []
    if not recent:
        recent = [
            {"type": task.get("name", "task"), "message": task.get("description", "Task dibuat"), "status": task.get("status"), "created_at": task.get("updated_at") or task.get("created_at", "")}
            for task in reversed(tasks[-4:])
        ]
    activity_rows = []
    for item in recent:
        event_type = str(item.get("type") or item.get("name") or "activity").lower()
        event_data = item.get("data") if isinstance(item.get("data"), dict) else {}
        state = str(item.get("status") or event_data.get("status") or "").lower()
        if not state:
            state = "failed" if any(word in event_type for word in ("failed", "error", "cancel")) else "running" if any(word in event_type for word in ("started", "running")) else "succeeded" if any(word in event_type for word in ("completed", "succeeded", "finished")) else str(item.get("level") or "info").lower()
        badge = "done" if state in {"succeeded", "completed", "ready_for_release", "resolved"} else "failed" if state in {"failed", "error", "needs_attention"} else "pending" if state in {"pending", "warning"} else ""
        title = escape(event_type.replace("_", " ").title())
        detail = escape(str(item.get("message") or "")[:95])
        timestamp = escape(str(item.get("created_at") or "")[:16].replace("T", " "))
        activity_rows.append(
            f'<div class="aogi-task-activity-row"><span class="aogi-task-activity-icon">✦</span>'
            f'<div><div class="aogi-task-activity-name">{title}</div><div class="aogi-task-activity-time">{timestamp or detail}</div></div>'
            f'<span class="aogi-task-badge {badge}">{escape(status_label(state))}</span></div>'
        )
    if not activity_rows:
        activity_rows.append('<div class="aogi-task-activity-row"><span class="aogi-task-activity-icon">✦</span><div><div class="aogi-task-activity-name">Belum ada aktivitas</div><div class="aogi-task-activity-time">Aktivitas proyek akan muncul di sini</div></div><span class="aogi-task-badge pending">Menunggu</span></div>')
    agents: dict[str, list[dict[str, Any]]] = {}
    for task in tasks:
        agents.setdefault(str(task.get("agent") or "agent"), []).append(task)
    agent_rows = []
    for agent_name, agent_tasks in sorted(agents.items(), key=lambda pair: (-len(pair[1]), pair[0]))[:5]:
        agent_done = sum(task.get("status") == "succeeded" for task in agent_tasks)
        agent_running = sum(task.get("status") == "running" for task in agent_tasks)
        agent_pct = round(100 * agent_done / len(agent_tasks)) if agent_tasks else 0
        agent_rows.append(
            f'<div class="aogi-task-agent-row"><div class="aogi-task-agent-top"><b>{escape(status_label(agent_name))}</b>'
            f'<span>{agent_done}/{len(agent_tasks)} selesai{f" · {agent_running} aktif" if agent_running else ""}</span></div>'
            f'<div class="aogi-task-agent-track"><i style="width:{agent_pct}%"></i></div></div>'
        )
    if not agent_rows:
        agent_rows.append('<div class="aogi-task-empty">Agent akan tampil saat task dibuat.</div>')
    issue_rows = []
    for bug in open_bugs[:4]:
        severity = str(bug.get("severity") or "medium").lower()
        issue_rows.append(
            f'<div class="aogi-task-issue-row"><span class="aogi-task-issue-dot {"critical" if severity in {"critical", "high"} else ""}"></span>'
            f'<span>{escape(str(bug.get("title") or "Temuan terbuka")[:68])}</span><small>{escape(status_label(severity))}</small></div>'
        )
    if not issue_rows:
        issue_rows.append('<div class="aogi-task-empty">Tidak ada temuan terbuka ✨</div>')
    title = escape(str(project.get("name") or "Proyek tanpa nama"))
    target = escape(TARGET_LABELS.get(str(project.get("target")), str(project.get("target") or "Proyek")))
    status = escape(status_label(project.get("status")))
    phase = escape(status_label(project.get("phase")))
    return (
        f'<div class="aogi-task-projectbar"><span class="aogi-task-kpi-icon">◈</span><span><b>{title}</b><br><small>{target} · {phase} · {status} · {progress}%</small></span></div>'
        '<div class="aogi-task-kpis">'
        f'<div class="aogi-task-kpi"><div class="aogi-task-kpi-top"><span class="aogi-task-kpi-icon">▦</span>Total proyek</div><div class="aogi-task-kpi-value">{total_projects:,}</div><div class="aogi-task-kpi-note">Proyek tersimpan</div></div>'
        f'<div class="aogi-task-kpi"><div class="aogi-task-kpi-top"><span class="aogi-task-kpi-icon">◉</span>Sedang berjalan</div><div class="aogi-task-kpi-value">{active_projects:,}</div><div class="aogi-task-kpi-note">Proyek aktif sekarang</div></div>'
        f'<div class="aogi-task-kpi"><div class="aogi-task-kpi-top"><span class="aogi-task-kpi-icon">✓</span>Task selesai</div><div class="aogi-task-kpi-value">{done:,}<small style="font-size:.8rem;color:#9992aa"> / {total:,}</small></div><div class="aogi-task-kpi-note">Di run terpilih</div></div>'
        f'<div class="aogi-task-kpi"><div class="aogi-task-kpi-top"><span class="aogi-task-kpi-icon">⚑</span>Temuan terbuka</div><div class="aogi-task-kpi-value">{len(open_bugs):,}</div><div class="aogi-task-kpi-note">{ready_projects:,} proyek siap rilis</div></div>'
        '</div>'
        '<div class="aogi-task-panels">'
        '<div class="aogi-task-panel"><div class="aogi-task-panel-head"><h2 class="aogi-task-panel-title">Run progress</h2>'
        f'<span class="aogi-task-panel-meta">{escape(status_label(project.get("status")))} · {progress}%</span></div>'
        f'<svg class="aogi-task-chart" viewBox="0 0 100 38" role="img" aria-label="Progress task graph"><defs><linearGradient id="taskChartFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="#bd75ff" stop-opacity=".68"/><stop offset="100%" stop-color="#6d35c8" stop-opacity=".04"/></linearGradient><linearGradient id="taskChartLine"><stop stop-color="#8b5cf6"/><stop offset="100%" stop-color="#e0a8ff"/></linearGradient></defs>'
        '<path d="M5 7H95 M5 17H95 M5 27H95" stroke="rgba(218,198,255,.11)" stroke-width=".25" stroke-dasharray="1 1"/>'
        f'<path d="{fill_path}" fill="url(#taskChartFill)"/><path d="{line_path}" fill="none" stroke="url(#taskChartLine)" stroke-width=".8" stroke-linecap="round" stroke-linejoin="round"/>'
        f'</svg><div class="aogi-task-chart-labels"><span>Mulai</span><span>Task graph · {total} task</span><span>Rilis</span></div>'
        f'<div class="aogi-task-legend"><span class="done"><i></i>Selesai {done}</span><span><i></i>Berjalan {counts["running"]}</span><span class="pending"><i></i>Menunggu {counts["pending"]}</span><span class="failed"><i></i>Gagal {counts["failed"]}</span></div></div>'
        f'<div class="aogi-task-panel"><div class="aogi-task-panel-head"><h2 class="aogi-task-panel-title">Aktivitas terbaru</h2><span class="aogi-task-panel-meta">{len(events)} event</span></div>'
        f'<div class="aogi-task-activity">{"".join(activity_rows)}</div></div></div>'
        f'<div class="aogi-task-panels"><div class="aogi-task-panel"><div class="aogi-task-panel-head"><h2 class="aogi-task-panel-title">Agent workload</h2><span class="aogi-task-panel-meta">{len(agents)} agent</span></div><div class="aogi-task-agents">{"".join(agent_rows)}</div></div>'
        f'<div class="aogi-task-panel"><div class="aogi-task-panel-head"><h2 class="aogi-task-panel-title">Temuan terbuka</h2><span class="aogi-task-panel-meta">{len(open_bugs)} issue</span></div><div class="aogi-task-issues">{"".join(issue_rows)}</div></div></div>'
        '<div class="aogi-task-bottom"><div class="aogi-task-panel"><div class="aogi-task-panel-head"><h2 class="aogi-task-panel-title">Status sistem</h2><span class="aogi-task-panel-meta">Run terpilih</span></div>'
        f'<div class="aogi-task-system"><i class="aogi-task-system-dot"></i><span><b>{status}</b><br><small style="color:#8d879e">{phase} · {progress}% progres</small></span></div></div>'
        '<div class="aogi-task-panel"><div class="aogi-task-panel-head"><h2 class="aogi-task-panel-title">Akses cepat</h2><span class="aogi-task-panel-meta">Workspace</span></div>'
        '<div class="aogi-task-quick"><div class="aogi-task-quick-item"><span class="aogi-task-quick-icon">◉</span>Task graph</div><div class="aogi-task-quick-item"><span class="aogi-task-quick-icon">◷</span>Timeline</div><div class="aogi-task-quick-item"><span class="aogi-task-quick-icon">⚑</span>Temuan</div><div class="aogi-task-quick-item"><span class="aogi-task-quick-icon">▤</span>File & laporan</div></div></div></div>'
    )


@st.fragment(run_every="5s")
def render_task_page() -> None:
    """Render halaman task dalam panel bertema dashboard."""
    css = (ROOT / "aogx_build" / "task_page.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    with st.container(key="aogi_task_workspace"):
        _render_task_page_content()


def _render_task_page_content() -> None:
    """Halaman operasi proyek: task, timeline, findings, dan artefak build."""
    st.markdown('<div class="aogi-task-heading"><div><div class="aogi-task-eyebrow">AOGI.Build · Workspace</div><h1 class="aogi-task-title">Task command center</h1><p class="aogi-task-subtitle">Pantau agent, progres build, temuan, dan file proyek dalam satu tempat.</p></div><div class="aogi-live-pill"><i class="aogi-live-dot"></i> Sinkron otomatis · 5 detik</div></div>', unsafe_allow_html=True)

    try:
        projects = list_projects()
    except Exception as exc:  # noqa: BLE001 - backend bisa belum siap
        st.error(f"Tidak dapat memuat proyek: {exc}")
        return
    if not projects:
        st.info("Belum ada proyek. Mulai build dari halaman Agent; proyek baru akan muncul di sini.")
        return

    known_ids = {str(project.get("id")) for project in projects}
    selected = st.session_state.get("aogi_task_project")
    if selected not in known_ids:
        active_id = st.session_state.get("aogi_active_project_id")
        selected = active_id if active_id in known_ids else str(projects[0]["id"])
        st.session_state["aogi_task_project"] = selected
    chosen_id = st.selectbox(
        "Cari atau pilih proyek",
        options=[str(project["id"]) for project in projects],
        format_func=lambda project_id: _task_project_label(next((item for item in projects if str(item["id"]) == project_id), {})),
        key="aogi_task_project",
        label_visibility="visible",
    )
    try:
        project = get_project(chosen_id)
    except Exception as exc:  # noqa: BLE001
        st.error(f"Tidak dapat memuat detail proyek: {exc}")
        return

    try:
        tasks = project_tasks(chosen_id)
        tasks_error = None
    except Exception as exc:  # noqa: BLE001
        tasks = []
        tasks_error = str(exc)
    try:
        bugs = project_bugs(chosen_id)
        bugs_error = None
    except Exception as exc:  # noqa: BLE001
        bugs = []
        bugs_error = str(exc)
    try:
        events_response = project_events(chosen_id, limit=200)
        events = events_response.get("events", []) if isinstance(events_response, dict) else []
        events_error = None
    except Exception as exc:  # noqa: BLE001
        events = []
        events_error = str(exc)
    try:
        files = project_files(chosen_id)
        files_error = None
    except Exception as exc:  # noqa: BLE001
        files = []
        files_error = str(exc)

    open_bug_count = sum(str(bug.get("status") or "open") == "open" for bug in bugs)
    st.markdown(_task_dashboard_markup(projects, project, tasks, bugs, events), unsafe_allow_html=True)
    status = status_label(project.get("status"))
    progress = max(0, min(100, int(project.get("progress") or 0)))
    st.progress(progress, text=f"{status} · {progress}% · Tahap: {status_label(project.get('phase'))}")
    if project.get("error"):
        st.error(str(project["error"]))
    _render_task_controls(project)
    if tasks_error:
        st.warning(f"Task belum dapat dimuat: {tasks_error}")
    tabs = st.tabs([
        f"◈  Task graph  ·  {len(tasks)}",
        f"◷  Timeline  ·  {len(events)}",
        f"⚑  Temuan  ·  {open_bug_count}",
        "▤  File & laporan",
    ])

    with tabs[0]:
        if not tasks:
            st.info("Belum ada task pada run ini. Mulai atau coba lagi proyek untuk membuat task graph.")
        else:
            counts: dict[str, int] = {}
            for task in tasks:
                key = str(task.get("status") or "unknown")
                counts[key] = counts.get(key, 0) + 1
            summary = st.columns(4)
            for column, label, state in zip(summary, ("Berjalan", "Menunggu", "Selesai", "Gagal"), ("running", "pending", "succeeded", "failed")):
                column.metric(label, counts.get(state, 0))
            st.markdown(_task_cards_markup(tasks), unsafe_allow_html=True)

    with tabs[1]:
        if events_error:
            st.warning(f"Timeline belum dapat dimuat: {events_error}")
        if not events:
            st.info("Belum ada aktivitas untuk proyek ini.")
        else:
            for event in reversed(events):
                level = str(event.get("level") or "info").lower()
                icon = "🔴" if level == "error" else "🟠" if level == "warning" else "•"
                timestamp = str(event.get("created_at") or "")
                event_title = f"{icon} {timestamp} · {status_label(event.get('type'))}"
                with st.expander(event_title, expanded=level == "error"):
                    st.write(str(event.get("message") or ""))
                    meta = [str(value) for value in (event.get("agent"), event.get("task_id"), event.get("run_id")) if value]
                    if meta:
                        st.caption(" · ".join(meta))
                    if event.get("data"):
                        st.json(event["data"])

    with tabs[2]:
        if bugs_error:
            st.warning(f"Temuan belum dapat dimuat: {bugs_error}")
        if bugs:
            open_bugs = [bug for bug in bugs if str(bug.get("status") or "open") == "open"]
            st.markdown(findings_html(open_bugs), unsafe_allow_html=True)
            for bug in bugs:
                severity = status_label(bug.get("severity") or "medium")
                with st.expander(f"{severity} · {bug.get('title') or bug.get('summary') or 'Temuan'} · {status_label(bug.get('status'))}"):
                    st.write(str(bug.get("description") or bug.get("message") or bug.get("summary") or ""))
                    if bug.get("file_path"):
                        location = f"{bug['file_path']}:{bug['line_number']}" if bug.get("line_number") else str(bug["file_path"])
                        st.caption(f"File: {location}")
                    if bug.get("solution"):
                        st.caption(f"Solusi tercatat: {bug['solution']}")
            report = bugs_markdown(str(project.get("name") or "Proyek"), open_bugs).encode("utf-8")
            st.download_button("⬇ Unduh BUG_REPORT.md", report, file_name="BUG_REPORT.md", mime="text/markdown", key=f"task_bug_report_{chosen_id}")
        else:
            st.success("Belum ada temuan yang tercatat.")

    with tabs[3]:
        if files_error:
            st.warning(f"Daftar file belum dapat dimuat: {files_error}")
        if files:
            st.caption(f"{len(files)} file · ZIP mencakup seluruh file workspace yang tersedia.")
            file_options = [str(item.get("path") or "") for item in files]
            selected_file = st.selectbox("Pilih file untuk preview", file_options, key=f"task_file_{chosen_id}")
            file_item = next((item for item in files if item.get("path") == selected_file), {})
            file_data = _file_download_bytes(chosen_id, selected_file, int(file_item.get("size") or 0))
            if file_data is not None:
                st.download_button("⬇ Unduh file", file_data, file_name=Path(selected_file).name, key=f"task_file_download_{chosen_id}_{selected_file}")
            ext = Path(selected_file).suffix.lower().lstrip(".")
            if ext in IMAGE_EXTS:
                st.info("Preview gambar belum tersedia; file dapat diunduh.")
            elif ext in CODE_EXTS | TEXT_EXTS:
                try:
                    content = project_file_content(chosen_id, path=selected_file).get("content", "")
                    st.code(str(content)[:100_000], language=ext if ext in {"python", "javascript", "typescript", "json", "html", "css", "sql", "bash", "yaml", "toml"} else None)
                    if len(str(content)) > 100_000:
                        st.caption("Preview dipotong pada 100 KB; unduh file untuk isi lengkap.")
                except Exception as exc:  # noqa: BLE001 - file mungkin biner atau dibatasi
                    st.info(f"Preview tidak tersedia: {exc}")
            else:
                st.caption(f"{_FILE_KIND_LABELS[_file_kind(ext)]} · {_human_size(int(file_item.get('size') or 0))}")
            try:
                history = project_file_history(chosen_id, path=selected_file)
            except Exception:
                history = []
            if history:
                with st.expander("Riwayat perubahan file"):
                    for version in history[:20]:
                        st.caption(f"{version.get('created_at', '')} · {status_label(version.get('change_type'))} · {version.get('size', 0)} B · task {version.get('task_id') or '—'}")
            try:
                zip_data = _project_zip_bytes(chosen_id, files)
            except Exception:
                zip_data = None
            if zip_data is not None:
                st.download_button("⬇ Unduh seluruh workspace (ZIP)", zip_data, file_name=f"{slugify(str(project.get('name') or 'project'))}-source.zip", mime="application/zip", key=f"task_workspace_zip_{chosen_id}")
        else:
            st.info("Workspace belum memiliki file.")

        report_columns = st.columns(3)
        with report_columns[0]:
            with st.expander("Riset"):
                try:
                    research = project_research(chosen_id)
                except Exception as exc:  # noqa: BLE001
                    research = []
                    st.caption(f"Riset belum tersedia: {exc}")
                if research:
                    for item in research[:30]:
                        st.markdown(f"**{item.get('title') or item.get('query') or 'Sumber'}**")
                        if item.get("url"):
                            st.markdown(f"[{item['url']}]({item['url']})")
                        if item.get("content"):
                            st.caption(str(item["content"])[:500])
                else:
                    st.caption("Belum ada sumber riset.")
        with report_columns[1]:
            with st.expander("Hasil pengujian"):
                try:
                    test_runs = project_tests(chosen_id)
                except Exception as exc:  # noqa: BLE001
                    test_runs = []
                    st.caption(f"Hasil pengujian belum tersedia: {exc}")
                if test_runs:
                    for test in test_runs[:20]:
                        st.markdown(f"**{status_label(test.get('status'))}** · {test.get('created_at', '')}")
                        if test.get("output"):
                            st.code(str(test["output"])[:4000])
                else:
                    st.caption("Belum ada hasil pengujian.")
        with report_columns[2]:
            with st.expander("Rilis & quality gate"):
                try:
                    release = project_release(chosen_id)
                    st.json({"status": release.get("status"), "quality_gate": release.get("quality_gate"), "acceptance_criteria": release.get("acceptance_criteria"), "artifacts": release.get("artifacts"), "external_actions": release.get("external_actions")})
                except Exception as exc:  # noqa: BLE001
                    st.caption(f"Laporan rilis belum tersedia: {exc}")

    footer_left, footer_right = st.columns([1, 5])
    with footer_left:
        if st.button("↻ Refresh", key=f"task_refresh_{chosen_id}"):
            st.rerun()
    with footer_right:
        st.caption(f"Dibuat {project.get('created_at') or '—'} · Diperbarui {project.get('updated_at') or '—'}")


def main() -> None:
    load_streamlit_secrets()
    ensure_session()
    page = render_sidebar()
    if page == "dashboard":
        render_dashboard()
        return
    # Keluar dari dashboard: penanda dilepas agar saat kembali, halaman
    # dimulai lagi dari atas (bukan dari posisi scroll terakhir).
    st.session_state.pop("aogi_dashboard_seen", None)
    if page == "task":
        render_task_page()
        return
    if page != "agent":
        return  # Support dan Settings menyusul
    # A new OAuth tab has a different Streamlit session. Relay its callback to
    # the opener composer, which still owns state/PKCE. Never exchange a code
    # in a fresh unbound session or insert a zero-height redirect iframe here.
    query = dict(st.query_params)
    oauth_callback = {}
    if query.get("code") or query.get("error"):
        if st.session_state.get(OAUTH_STATE_KEY):
            complete_oauth(query)
        else:
            oauth_callback = {k: query[k] for k in ("code", "state", "error", "error_description") if k in query}
    if st.session_state["aogi_messages"]:
        render_messages()
    elif (
        pending_submission() is not None
        or isinstance(st.session_state.get("aogi_think"), dict)
        or isinstance(st.session_state.get("aogi_wizard"), dict)
    ):
        pass  # pesan baru / fase thinking / kartu: hero (logo + judul) disembunyikan
    else:
        render_hero()

    project_id = st.session_state.get("aogi_active_project_id")
    if project_id:
        project = get_project(project_id)
        tracked = st.session_state.get("aogi_tracked_projects", set())
        notified = st.session_state.get("aogi_notified_projects", set())
        if project["status"] in RUNNING_STATUSES:
            render_live_status(project_id)
        elif project_id in tracked and project_id not in notified:
            ready = project["status"] == "ready_for_release"
            append_message(
                "assistant",
                project_status_text(project_id),
                log_html=render_log_html(project_id),
                download=ready,
                findings=not ready,
                project_id=project_id,
            )
            if ready:
                # Penjelasan akhir: cara menjalankan sampai langkah berikutnya.
                append_message("assistant", run_guide_text(str(project.get("target") or "static-web")))
            notified.add(project_id)
            st.session_state["aogi_notified_projects"] = notified
            st.rerun()

    # Kolom chat input digambar lebih dulu: fase thinking di bawah ini memblokir
    # run lalu `st.rerun()`, jadi komponen input harus sudah dikirim ke browser.
    submission = composer(
        key="aogx_composer",
        show_pills=not st.session_state["aogi_messages"],
        oauth_callback=oauth_callback,
        **repo_composer_props(),
    )

    # Composer is always emitted before optional UI so dialogs cannot prevent
    # its render and OAuth never changes its delta position.
    if st.session_state.get(REPO_DIALOG_KEY):
        repo_connect_dialog()

    # Dock mengambang: fase thinking lalu kartu interaksi — keduanya di atas
    # kolom chat input (fixed), bukan pesan di dalam kolom chat.
    thinking = st.session_state.get("aogi_think")
    if isinstance(thinking, dict):
        render_thinking_dock(thinking)  # berakhir dengan st.rerun()
    render_card_dock()

    # Jawaban chat tertunda dijawab setelah komposer: pesan pengguna sudah
    # tampil, kolom input tetap hidup, dan indikatornya dock di atas input.
    pending_chat = st.session_state.get("aogi_chat_pending")
    if isinstance(pending_chat, dict):
        process_chat_pending(pending_chat)  # berakhir dengan st.rerun()

    if isinstance(submission, dict) and submission.get("id") != st.session_state.get("aogx_last_submission"):
        st.session_state["aogx_last_submission"] = submission.get("id")
        if submission.get("action"):
            handle_repo_action(submission)
        elif isinstance(submission.get("card"), dict):
            handle_card_response(dict(submission["card"]))
        else:
            attachments = decode_attachments(submission.get("files"))
            handle_prompt(
                str(submission.get("text") or ""),
                mode=submission.get("mode", "auto"),
                target=submission.get("target", "static-web"),
                attachments=attachments,
                regen=bool(submission.get("regen")),
            )


if __name__ == "__main__":
    main()
