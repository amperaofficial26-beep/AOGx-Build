from __future__ import annotations

import base64
import binascii
import time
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
    project_file_content,
    project_files,
    project_tasks,
)
from aogx_build.chat import generate_chat_reply, is_build_request
from aogx_build.chat_ui import write_panel_html
from aogx_build.live_log import (
    _file_preview,
    build_log,
    current_activity,
    loader_html,
    render_log_html,
)
from aogx_build.live_log import load_css as load_live_log_css
from aogx_build.schemas import ProjectCreate
from aogx_build.sidebar import render_sidebar
from aogx_build.streamlit_config import apply_streamlit_secrets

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
    f"{(ROOT / 'aogx_build' / 'chat_ui.css').read_text()}{load_live_log_css()}</style>",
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
        if not current.get("providers_configured"):
            notices.append("Mode deterministic aktif: provider AI belum dikonfigurasi.")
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
            if message.get("content"):
                st.markdown(message["content"])
            if message.get("log_html"):
                with st.expander("Log build", expanded=False):
                    st.markdown(message["log_html"], unsafe_allow_html=True)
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
            st.error(f"Tidak dapat membaca status proyek: {exc}")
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
        if pending:
            st.caption(f"Menampilkan langkah {shown} dari {len(items)}…")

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
            st.markdown(
                loader_html(stage, f"Proses berikutnya dalam ±{int(PROCESS_GAP)} detik…"),
                unsafe_allow_html=True,
            )
        elif project["status"] in RUNNING_STATUSES:
            verb, detail = current_activity(tasks)
            st.markdown(loader_html(verb, detail), unsafe_allow_html=True)

        if project["status"] in RUNNING_STATUSES and (notices := environment_notices()):
            st.caption(" ".join(notices))
        if project.get("error"):
            st.error(project["error"])
        if project["status"] not in RUNNING_STATUSES and not pending:
            if project["status"] == "ready_for_release":
                render_download_panel(project_id)
            else:
                st.warning(f"Run berakhir dengan status: {status_label(project['status'])}.")


def handle_chat_prompt(text: str) -> None:
    with st.chat_message("assistant"):
        placeholder = st.empty()
        placeholder.markdown(loader_html("Thinking"), unsafe_allow_html=True)
        try:
            reply = generate_chat_reply([
                {**item, "content": item.get("context", item["content"])}
                for item in st.session_state["aogi_messages"]
            ])
        except Exception as exc:  # noqa: BLE001 - chat must remain usable on provider failures
            reply = f"Maaf, saya gagal menghasilkan jawaban: {exc}"
        placeholder.empty()
        if any(not item.get("text") for item in st.session_state["aogi_messages"][-1].get("attachments", [])):
            reply += "\n\nCatatan: gambar dan file nonteks belum dapat dianalisis oleh backend."
        if any(item.get("truncated") for item in st.session_state["aogi_messages"][-1].get("attachments", [])):
            reply += "\n\nCatatan: isi lampiran teks dibatasi hingga 20.000 karakter total."
        st.markdown(reply)
    append_message("assistant", reply)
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
        handle_chat_prompt(last)
        return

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
        handle_chat_prompt(text)
        return

    parsed_target, instruction = parse_prompt(text)
    if text.split(maxsplit=1)[0].lower() in TARGET_PREFIXES:
        target = parsed_target
    elif target not in TARGET_LABELS:
        target = "static-web"
    if contexts:
        instruction += "\n\nLampiran teks (data dari pengguna):\n" + "\n\n".join(contexts)
    if len(instruction) < 10:
        append_message("assistant", "Jelaskan instruksinya sedikit lebih detail, minimal 10 karakter.")
        st.rerun()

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
    append_message(
        "assistant",
        f"Baik, saya mulai membuat **{project['name']}**.\n\n"
        f"Target: **{TARGET_LABELS.get(project['target'], project['target'])}**\n"
        + ("Catatan: lampiran gambar atau file nonteks belum dapat dibaca oleh backend.\n" if unreadable else "")
        + ("Catatan: isi lampiran teks dibatasi hingga 20.000 karakter total.\n" if any(item.get("truncated") for item in attachments) else "") +
        f"Project ID: `{project['id']}`\n\n"
        "Progres akan diperbarui otomatis di bawah.",
    )
    st.rerun()


def main() -> None:
    load_streamlit_secrets()
    ensure_session()
    if render_sidebar() != "agent":
        return  # Dashboard, Task, Support, dan Settings sengaja dikosongkan dulu
    if st.session_state["aogi_messages"]:
        render_messages()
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
                project_id=project_id,
            )
            notified.add(project_id)
            st.session_state["aogi_notified_projects"] = notified
            st.rerun()

    submission = composer(key="aogx_composer", show_pills=not st.session_state["aogi_messages"])
    if isinstance(submission, dict) and submission.get("id") != st.session_state.get("aogx_last_submission"):
        st.session_state["aogx_last_submission"] = submission.get("id")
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
