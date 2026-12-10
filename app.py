from __future__ import annotations

import base64
import binascii
import time
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from aogx_build.api.routes import (
    create_project,
    get_project,
    health,
    list_projects,
    project_tasks,
)
from aogx_build.chat import generate_chat_reply, is_build_request
from aogx_build.live_log import (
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

ROOT = Path(__file__).resolve().parent
composer = components.declare_component("aogx_composer", path=str(ROOT / "aogx_build" / "composer"))
st.markdown(f"<style>{(ROOT / 'aogx_build' / 'composer' / 'style.css').read_text()}{load_live_log_css()}</style>", unsafe_allow_html=True)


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


def render_messages() -> None:
    for message in st.session_state["aogi_messages"]:
        with st.chat_message(message["role"]):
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
        st.progress(int(project.get("progress") or 0) / 100)
        st.caption(
            f"{status_label(project['status'])} · {status_label(project['phase'])} · "
            f"{completed}/{len(tasks)} task selesai"
        )
        if project["status"] in RUNNING_STATUSES:
            verb, detail = current_activity(tasks)
            st.markdown(loader_html(verb, detail), unsafe_allow_html=True)
        # Konten baru tampil fade-blur; konten lama tidak dianimasikan ulang.
        items = build_log(project_id)
        sig_key = f"aogi_log_sig_{project_id}_{project.get('run_id')}"
        previous = st.session_state.get(sig_key)
        if previous is None:
            animate, fresh_from = "reveal", None
        elif previous != len(items):
            animate, fresh_from = "static", previous
        else:
            animate, fresh_from = "static", None
        st.session_state[sig_key] = len(items)
        st.markdown(render_log_html(project_id, items=items, fresh_from=fresh_from, animate=animate), unsafe_allow_html=True)
        if project["status"] in RUNNING_STATUSES and (notices := environment_notices()):
            st.caption(" ".join(notices))
        if project.get("error"):
            st.error(project["error"])
        if project["status"] not in RUNNING_STATUSES:
            if project["status"] == "ready_for_release":
                st.success("Aplikasi siap dirilis.")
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


def handle_prompt(prompt: str, *, mode: str = "auto", target: str = "static-web", attachments: list[dict[str, Any]] | None = None) -> None:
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
            append_message("assistant", project_status_text(project_id), log_html=render_log_html(project_id))
            notified.add(project_id)
            st.session_state["aogi_notified_projects"] = notified
            st.rerun()

    submission = composer(key="aogx_composer", show_pills=not st.session_state["aogi_messages"])
    if isinstance(submission, dict) and submission.get("id") != st.session_state.get("aogx_last_submission"):
        st.session_state["aogx_last_submission"] = submission.get("id")
        attachments = decode_attachments(submission.get("files"))
        handle_prompt(str(submission.get("text") or ""), mode=submission.get("mode", "auto"),
                      target=submission.get("target", "static-web"), attachments=attachments)


if __name__ == "__main__":
    main()
