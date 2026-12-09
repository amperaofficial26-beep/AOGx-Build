from __future__ import annotations

from typing import Any

import streamlit as st

from aogx_build.api.routes import (
    create_project,
    get_project,
    health,
    list_projects,
    project_tasks,
)
from aogx_build.chat import generate_chat_reply, is_build_request
from aogx_build.schemas import ProjectCreate
from aogx_build.streamlit_config import apply_streamlit_secrets

st.set_page_config(
    page_title="AOGI.Build",
    page_icon="◆",
    layout="centered",
    initial_sidebar_state="collapsed",
)

TARGET_PREFIXES = {
    "/web": "static-web",
    "/streamlit": "streamlit-github",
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

st.markdown(
    """
    <style>
        [data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stToolbar"] {
            display: none;
        }
        .block-container {
            max-width: 860px;
            padding-top: 24px;
            padding-bottom: 120px;
        }
        [data-testid="stChatMessage"] {
            border: 1px solid rgba(128, 128, 128, 0.18);
            border-radius: 16px;
            padding: 14px 16px;
            margin-bottom: 12px;
        }
    </style>
    """,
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


def initial_message() -> str:
    current = health()
    sandbox = current.get("sandbox") or {}
    lines = [
        "Halo! Saya **AOGI.Build**. Kita bisa ngobrol biasa seperti asisten AI, atau kamu bisa meminta saya membuat aplikasi.",
        "",
        "Untuk build, cukup tulis instruksi seperti `buatkan dashboard keuangan`. Target default adalah **Static Web**; kamu juga bisa memakai prefix `/streamlit`, `/flask`, `/fastapi`, `/react`, atau `/nextjs`.",
        "",
        "Perintah lain: `/help` dan `/status`.",
    ]
    if not current.get("providers_configured"):
        lines.extend(["", "Belum ada provider AI yang aktif, jadi saya akan memakai **mode deterministic**."])
    if not sandbox.get("full_isolation"):
        lines.extend(["", "Catatan: sandbox tidak berjalan dengan isolasi penuh. Eksekusi kode generated bisa terbatas."])
    return "\n".join(lines)


def ensure_session() -> None:
    if "aogi_messages" not in st.session_state:
        st.session_state["aogi_messages"] = []
    if "aogi_active_project_id" not in st.session_state:
        projects = list_projects()
        active = next((item for item in projects if item["status"] in RUNNING_STATUSES), None)
        st.session_state["aogi_active_project_id"] = active["id"] if active else (projects[0]["id"] if projects else None)
    if not st.session_state["aogi_messages"]:
        st.session_state["aogi_messages"].append({"role": "assistant", "content": initial_message()})


def render_messages() -> None:
    for message in st.session_state["aogi_messages"]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])


def append_message(role: str, content: str) -> None:
    st.session_state["aogi_messages"].append({"role": role, "content": content})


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


@st.fragment(run_every=3)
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
        st.markdown(f"**{project['name']}**")
        st.progress(int(project.get("progress") or 0) / 100)
        st.caption(
            f"{status_label(project['status'])} · {status_label(project['phase'])} · "
            f"{completed}/{len(tasks)} task selesai"
        )
        running_task = next((task for task in tasks if task.get("status") == "running"), None)
        if running_task:
            st.write(f"{str(running_task.get('name') or '').replace('_', ' ').title()}...")
        if project.get("error"):
            st.error(project["error"])
        if project["status"] not in RUNNING_STATUSES:
            if project["status"] == "ready_for_release":
                st.success("Aplikasi siap dirilis.")
            else:
                st.warning(f"Run berakhir dengan status: {status_label(project['status'])}.")


def handle_chat_prompt(text: str) -> None:
    with st.chat_message("assistant"):
        with st.spinner("AOGI.Build sedang mengetik..."):
            try:
                reply = generate_chat_reply(st.session_state["aogi_messages"])
            except Exception as exc:  # noqa: BLE001 - chat must remain usable on provider failures
                reply = f"Maaf, saya gagal menghasilkan jawaban: {exc}"
        st.markdown(reply)
    append_message("assistant", reply)
    st.rerun()


def handle_prompt(prompt: str) -> None:
    text = prompt.strip()
    if not text:
        return

    append_message("user", text)
    command = text.lower()
    if command in {"/help", "help"}:
        append_message(
            "assistant",
            "Kamu bisa mengobrol biasa. Jika ingin membuat aplikasi, tulis instruksi build secara langsung.\n\n"
            "Prefix target yang tersedia:\n"
            "- `/web` — Static Web\n"
            "- `/streamlit` — Streamlit\n"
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

    if not is_build_request(text):
        handle_chat_prompt(text)
        return

    target, instruction = parse_prompt(text)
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
        f"Project ID: `{project['id']}`\n\n"
        "Progres akan diperbarui otomatis di bawah.",
    )
    st.rerun()


def main() -> None:
    load_streamlit_secrets()
    ensure_session()
    render_messages()

    project_id = st.session_state.get("aogi_active_project_id")
    if project_id:
        project = get_project(project_id)
        tracked = st.session_state.get("aogi_tracked_projects", set())
        notified = st.session_state.get("aogi_notified_projects", set())
        if project["status"] in RUNNING_STATUSES:
            render_live_status(project_id)
        elif project_id in tracked and project_id not in notified:
            append_message("assistant", project_status_text(project_id))
            notified.add(project_id)
            st.session_state["aogi_notified_projects"] = notified
            st.rerun()

    prompt = st.chat_input("Ngobrol atau minta saya membuat aplikasi...")
    if prompt:
        handle_prompt(prompt)


if __name__ == "__main__":
    main()
