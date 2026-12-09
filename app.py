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
        :root {
            color-scheme: dark;
            --aogi-bg: #0a0910;
            --aogi-panel: #14121d;
            --aogi-text: #f5f2ff;
            --aogi-muted: #a39bb5;
            --aogi-purple: #a855f7;
            --aogi-pink: #ec4899;
            --aogi-cyan: #22d3ee;
        }
        html, body, [data-testid="stApp"] {
            background: var(--aogi-bg) !important;
            color: var(--aogi-text) !important;
        }
        [data-testid="stApp"] {
            background-image:
                radial-gradient(circle at 18% 0%, rgba(124, 58, 237, 0.16), transparent 34%),
                radial-gradient(circle at 88% 12%, rgba(34, 211, 238, 0.08), transparent 30%),
                radial-gradient(circle at 50% 100%, rgba(236, 72, 153, 0.08), transparent 38%) !important;
        }
        [data-testid="stHeader"], [data-testid="stSidebar"], [data-testid="stToolbar"], [data-testid="stFooter"] {
            display: none !important;
        }
        .block-container {
            max-width: 880px;
            padding-top: 48px;
            padding-bottom: 150px;
        }
        .aogi-hero {
            min-height: 52vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            text-align: center;
            padding: 32px 16px 80px;
        }
        .aogi-brand {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            color: #c4b5fd;
            font-size: 0.82rem;
            font-weight: 700;
            letter-spacing: 0.16em;
            text-transform: uppercase;
            margin-bottom: 18px;
        }
        .aogi-brand-dot {
            width: 10px;
            height: 10px;
            border-radius: 3px;
            background: linear-gradient(135deg, var(--aogi-purple), var(--aogi-pink));
            box-shadow: 0 0 18px rgba(168, 85, 247, 0.8);
            transform: rotate(45deg);
        }
        .aogi-hero h1 {
            margin: 0 0 10px;
            font-size: clamp(2rem, 5vw, 3.25rem);
            line-height: 1.08;
            font-weight: 650;
            letter-spacing: -0.045em;
            color: #faf7ff;
        }
        .aogi-hero p {
            margin: 0;
            color: var(--aogi-muted);
            font-size: clamp(0.98rem, 2vw, 1.12rem);
        }
        .aogi-hero-hint {
            margin-top: 26px;
            color: #7f7692;
            font-size: 0.82rem;
        }
        [data-testid="stChatMessage"] {
            background: transparent !important;
            border: 0 !important;
            box-shadow: none !important;
            padding: 0 !important;
            margin: 0 0 30px 0 !important;
            gap: 12px;
            width: 100%;
        }
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) {
            align-items: flex-start;
        }
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarAssistant"]) [data-testid="stChatMessageContent"] {
            background: transparent !important;
            border: 0 !important;
            padding: 2px 0 0 0 !important;
            color: #e9e3f5 !important;
            line-height: 1.65;
        }
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
            justify-content: flex-end;
            padding-left: 18% !important;
        }
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageAvatarUser"] {
            display: none !important;
        }
        [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] {
            max-width: 82%;
            background: linear-gradient(135deg, rgba(124, 58, 237, 0.34), rgba(236, 72, 153, 0.20)) !important;
            border: 1px solid rgba(196, 181, 253, 0.28) !important;
            border-radius: 18px 18px 5px 18px !important;
            padding: 12px 16px !important;
            color: #faf7ff !important;
            box-shadow: 0 12px 34px rgba(0, 0, 0, 0.28), inset 0 1px 0 rgba(255,255,255,0.05);
        }
        [data-testid="stChatMessage"] p,
        [data-testid="stChatMessage"] li {
            color: inherit !important;
        }
        [data-testid="stChatMessage"] code {
            background: rgba(255, 255, 255, 0.07) !important;
            color: #ddd6fe !important;
        }
        [data-testid="stChatInput"] {
            background:
                linear-gradient(var(--aogi-panel), var(--aogi-panel)) padding-box,
                linear-gradient(100deg, #7c3aed, #c026d3, #ec4899, #22d3ee, #7c3aed) border-box !important;
            background-size: 100% 100%, 300% 100% !important;
            border: 1.5px solid transparent !important;
            border-radius: 20px !important;
            box-shadow:
                0 0 0 1px rgba(168, 85, 247, 0.08),
                0 0 24px rgba(139, 92, 246, 0.24),
                0 18px 60px rgba(0, 0, 0, 0.42) !important;
            animation: aogi-input-glow 7s linear infinite;
            padding: 10px 12px !important;
        }
        [data-testid="stChatInput"]:focus-within {
            box-shadow:
                0 0 0 1px rgba(196, 181, 253, 0.18),
                0 0 34px rgba(168, 85, 247, 0.42),
                0 18px 60px rgba(0, 0, 0, 0.48) !important;
        }
        [data-testid="stChatInputTextArea"] {
            color: #f8f5ff !important;
            caret-color: #c4b5fd !important;
        }
        [data-testid="stChatInputTextArea"]::placeholder {
            color: #8f859f !important;
        }
        [data-testid="stChatInputSubmitButton"] {
            background: #f4f0ff !important;
            color: #17121f !important;
            border-radius: 50% !important;
            width: 38px !important;
            height: 38px !important;
            min-width: 38px !important;
            box-shadow: 0 6px 20px rgba(196, 181, 253, 0.22) !important;
        }
        [data-testid="stChatInputSubmitButton"]:disabled {
            background: #302a3d !important;
            color: #8d829e !important;
            box-shadow: none !important;
        }
        [data-testid="stChatInput"] button {
            color: #b9aecb !important;
        }
        @keyframes aogi-input-glow {
            0% { background-position: 0% 50%, 0% 50%; }
            100% { background-position: 0% 50%, 300% 50%; }
        }
        @media (prefers-reduced-motion: reduce) {
            [data-testid="stChatInput"] { animation: none; }
        }
        @media (max-width: 640px) {
            .block-container { padding-top: 24px; padding-bottom: 130px; }
            .aogi-hero { min-height: 46vh; padding-bottom: 50px; }
            [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
                padding-left: 6% !important;
            }
            [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) [data-testid="stChatMessageContent"] {
                max-width: 92%;
            }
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


def render_hero() -> None:
    current = health()
    sandbox = current.get("sandbox") or {}
    st.markdown(
        """
        <div class="aogi-hero">
            <div class="aogi-brand"><span class="aogi-brand-dot"></span>AOGI.Build</div>
            <h1>Halo</h1>
            <p>Mau ngobrol atau membuat aplikasi?</p>
            <div class="aogi-hero-hint">Coba tulis “buatkan dashboard keuangan”</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if not current.get("providers_configured"):
        st.caption("Mode deterministic aktif karena belum ada provider AI yang dikonfigurasi.")
    if not sandbox.get("full_isolation"):
        st.caption("Sandbox tidak berjalan dengan isolasi penuh; eksekusi kode generated bisa terbatas.")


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
            append_message("assistant", project_status_text(project_id))
            notified.add(project_id)
            st.session_state["aogi_notified_projects"] = notified
            st.rerun()

    prompt = st.chat_input("Tanya apa saja, atau minta saya membuat aplikasi...")
    if prompt:
        handle_prompt(prompt)


if __name__ == "__main__":
    main()
