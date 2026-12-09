from __future__ import annotations

from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from aogx_build.api.routes import (
    cancel_project,
    create_project,
    download_project,
    get_project,
    health,
    list_projects,
    list_providers,
    pause_project,
    project_bugs,
    project_events,
    project_file_content,
    project_file_history,
    project_files,
    project_release,
    project_research,
    project_tasks,
    project_tests,
    provider_models,
    provider_usage,
    resume_project,
    retry_project,
    start_project,
    stop_project,
    targets,
    test_provider,
    update_provider,
    update_routes,
)
from aogx_build.schemas import ProjectCreate, ProviderUpdate, RouteUpdate
from aogx_build.streamlit_config import apply_streamlit_secrets

st.set_page_config(
    page_title="AOGI.Build Console",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)

CAPABILITIES = ["general", "reasoning", "coding", "vision", "review", "rerank"]
RUNNING_STATUSES = {"running", "paused", "cancelling", "stopping"}


def status_label(value: str | None) -> str:
    return str(value or "unknown").replace("_", " ").title()


def duration_label(value: float | None) -> str:
    milliseconds = int(value or 0)
    if milliseconds < 1000:
        return f"{milliseconds} ms"
    return f"{milliseconds / 1000:.1f} s"


def project_label(project: dict[str, Any]) -> str:
    return f"{project['name']} · {status_label(project['status'])} · {project['id'][:12]}"


def command_label(command: Any) -> str:
    if isinstance(command, dict):
        if isinstance(command.get("command"), list):
            return " ".join(str(part) for part in command["command"])
        return str(command.get("feature") or command.get("category") or command)
    return str(command or "")


def load_streamlit_secrets() -> dict[str, Any]:
    if st.session_state.get("aogi_secrets_loaded"):
        return st.session_state.get("aogi_secrets_summary") or {"providers": [], "routes": False, "errors": []}
    try:
        summary = apply_streamlit_secrets(st.secrets)
    except Exception as exc:  # noqa: BLE001 - local runs may not have a secrets file
        summary = {"providers": [], "routes": False, "errors": [f"Streamlit Secrets belum tersedia: {exc}"]}
    st.session_state["aogi_secrets_summary"] = summary
    st.session_state["aogi_secrets_loaded"] = True
    return summary


def render_system_status() -> str:
    current = health()
    sandbox = current.get("sandbox") or {}
    with st.sidebar:
        st.header("Status sistem")
        st.write(f"**Versi:** {current.get('version', '-')}")
        st.write(f"**Sandbox:** {sandbox.get('backend', 'unknown')}")
        st.write(f"**Provider aktif:** {current.get('providers_configured', 0)}")
        st.write(f"**Tavily:** {'aktif' if current.get('tavily_configured') else 'belum diatur'}")
        secrets_summary = st.session_state.get("aogi_secrets_summary") or {}
        secret_providers = secrets_summary.get("providers") or []
        st.write(f"**API key dari Secrets:** {len(secret_providers)}")
        if secrets_summary.get("routes"):
            st.write("**Routing:** dimuat dari Secrets")
        for error in secrets_summary.get("errors") or []:
            st.warning(error)
        if not sandbox.get("full_isolation"):
            st.warning(
                "Sandbox tidak berjalan dengan isolasi penuh. UI dapat digunakan, "
                "tetapi eksekusi kode generated bisa ditolak atau terbatas."
            )
        st.divider()
        page = st.radio("Halaman", ["Dashboard", "Proyek baru", "Providers"], key="aogi_page")
        auto_refresh = st.checkbox("Auto refresh setiap 5 detik", value=False, key="aogi_auto_refresh")
        if auto_refresh:
            components.html(
                "<script>setTimeout(() => window.parent.location.reload(), 5000)</script>",
                height=0,
            )
        if st.button("Refresh data", width="stretch"):
            st.rerun()
    return page


def render_new_project() -> None:
    st.header("Buat proyek baru")
    st.caption("AOGI.Build akan menyusun spesifikasi, arsitektur, kode, pengujian, dan laporan rilis.")

    available_targets = targets()
    target_by_id = {item["id"]: item for item in available_targets}

    with st.form("aogi_new_project", clear_on_submit=False):
        name = st.text_input("Nama proyek", placeholder="Contoh: Dashboard Keuangan")
        instruction = st.text_area(
            "Instruksi aplikasi",
            height=180,
            placeholder="Jelaskan aplikasi yang ingin dibuat, fitur utama, dan teknologi yang diinginkan.",
        )
        target_id = st.selectbox(
            "Target",
            options=list(target_by_id),
            format_func=lambda value: target_by_id[value]["name"],
        )
        st.caption(target_by_id[target_id]["description"])
        framework = st.text_input("Framework opsional", placeholder="Biarkan kosong untuk default target")
        requirements_text = st.text_area(
            "Requirements opsional",
            height=100,
            placeholder="Satu requirement per baris\nContoh:\nTampilan responsif\nGunakan SQLite lokal",
        )
        columns = st.columns(3)
        max_iterations = columns[0].number_input("Maksimum iterasi", min_value=1, max_value=10, value=3)
        token_budget = columns[1].number_input("Token budget", min_value=1000, max_value=5000000, value=120000, step=1000)
        monetary_budget = columns[2].number_input("Budget biaya (USD)", min_value=0.0, max_value=10000.0, value=10.0, step=1.0)
        max_duration_seconds = st.number_input(
            "Batas durasi run (detik)",
            min_value=60,
            max_value=14400,
            value=1800,
            step=60,
        )
        auto_start = st.checkbox("Langsung jalankan autonomous run", value=True)
        submitted = st.form_submit_button("Buat proyek", type="primary", width="stretch")

    if not submitted:
        return

    requirements = [line.strip() for line in requirements_text.splitlines() if line.strip()]
    try:
        payload = ProjectCreate(
            name=name.strip() or None,
            instruction=instruction.strip(),
            target=target_id,
            framework=framework.strip() or None,
            requirements=requirements,
            max_iterations=int(max_iterations),
            token_budget=int(token_budget),
            monetary_budget=float(monetary_budget),
            max_duration_seconds=int(max_duration_seconds),
            auto_start=auto_start,
        )
        project = create_project(payload)
    except Exception as exc:  # noqa: BLE001 - surface validation and backend errors in the UI
        st.error(f"Gagal membuat proyek: {exc}")
        return

    st.session_state["aogi_selected_project"] = project["id"]
    st.session_state["aogi_page"] = "Dashboard"
    st.success(f"Proyek '{project['name']}' berhasil dibuat.")
    st.rerun()


def render_project_controls(project_id: str, project: dict[str, Any]) -> None:
    status = project["status"]
    running = status in RUNNING_STATUSES
    columns = st.columns(6)
    actions = [
        ("Start", start_project, not running),
        ("Pause", pause_project, status == "running"),
        ("Resume", resume_project, status == "paused"),
        ("Retry", retry_project, not running),
        ("Cancel", cancel_project, status not in {"draft", "ready_for_release", "failed", "cancelled", "stopped"}),
        ("Stop", stop_project, status not in {"draft", "ready_for_release", "failed", "cancelled", "stopped"}),
    ]
    for column, (label, action, enabled) in zip(columns, actions, strict=True):
        if column.button(label, disabled=not enabled, key=f"aogi_control_{label}", width="stretch"):
            try:
                action(project_id)
                st.success(f"Control {label} dikirim.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001 - control failures must be visible
                st.error(f"Control {label} gagal: {exc}")


def render_overview(project: dict[str, Any], tasks: list[dict[str, Any]]) -> None:
    specification = project.get("specification") or {}
    architecture = project.get("architecture") or {}
    quality_gate = project.get("quality_gate") or {}

    columns = st.columns(4)
    columns[0].metric("Progress", f"{project.get('progress', 0)}%")
    columns[1].metric("Iterasi", f"{project.get('iteration', 0)}/{project.get('max_iterations', 0)}")
    columns[2].metric("Token used", f"{int(project.get('tokens_used') or 0):,}")
    columns[3].metric("Biaya", f"${float(project.get('cost_used') or 0):.4f}")

    st.subheader("Spesifikasi")
    st.write(specification.get("summary") or project.get("instruction") or "Spesifikasi belum tersedia.")
    features = specification.get("features") or []
    if features:
        for feature in features:
            st.write(f"- {feature}")

    with st.expander("Arsitektur", expanded=False):
        st.json(architecture or {"status": "Belum tersedia"})

    st.subheader("Quality gate")
    checks = quality_gate.get("checks") or {}
    if checks:
        st.dataframe(
            [{"check": str(key).replace("_", " ").title(), "status": "PASS" if value else "FAIL"} for key, value in checks.items()],
            hide_index=True,
            width="stretch",
        )
        st.caption(f"Status gate: {status_label(quality_gate.get('status') or project.get('status'))}")
    else:
        st.info("Quality gate belum dievaluasi.")

    st.subheader("Task pipeline")
    if tasks:
        rows = []
        for task in tasks:
            rows.append(
                {
                    "task": str(task.get("name") or "").replace("_", " ").title(),
                    "agent": task.get("agent"),
                    "status": status_label(task.get("status")),
                    "attempt": f"{task.get('attempts', 0)}/{task.get('max_attempts', 0)}",
                    "durasi": duration_label(task.get("duration_ms")),
                    "provider/model": task.get("model") or task.get("provider") or "local/deterministic",
                    "error": task.get("error") or "",
                }
            )
        st.dataframe(rows, hide_index=True, width="stretch")
    else:
        st.info("Belum ada task untuk run ini.")


def render_activity(project_id: str) -> None:
    payload = project_events(project_id, after_id=0, limit=300)
    events = list(reversed(payload.get("events") or []))
    if not events:
        st.info("Belum ada event sistem.")
        return
    for event in events[:100]:
        level = event.get("level") or "info"
        icon = {"error": "❌", "warning": "⚠️", "success": "✅"}.get(level, "•")
        st.write(f"{icon} `{event.get('created_at', '')}` **{event.get('type', '')}** — {event.get('message', '')}")


def render_files(project_id: str) -> None:
    files = project_files(project_id)
    if not files:
        st.info("Workspace belum memiliki file.")
        return
    paths = [item["path"] for item in files]
    selected = st.selectbox("Pilih file", paths, key=f"aogi_file_{project_id}")
    if not selected:
        return
    try:
        payload = project_file_content(project_id, path=selected)
    except Exception as exc:  # noqa: BLE001 - file errors are shown inline
        st.error(f"Gagal membaca file: {exc}")
        return
    suffix = "." + payload.get("path", selected).rsplit(".", 1)[-1].lower()
    language = {
        ".py": "python",
        ".js": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".html": "html",
        ".css": "css",
        ".json": "json",
        ".md": "markdown",
        ".yml": "yaml",
        ".yaml": "yaml",
        ".toml": "toml",
    }.get(suffix, "text")
    st.code(payload.get("content") or "", language=language)
    with st.expander("Riwayat versi file", expanded=False):
        history = project_file_history(project_id, path=selected)
        if history:
            st.dataframe(history, hide_index=True, width="stretch")
        else:
            st.info("Belum ada histori file.")


def render_testing(project_id: str) -> None:
    tests = project_tests(project_id)
    bugs = project_bugs(project_id)
    research = project_research(project_id)
    columns = st.columns(4)
    columns[0].metric("Test lulus", sum(item.get("status") == "passed" for item in tests))
    columns[1].metric("Test gagal", sum(item.get("status") == "failed" for item in tests))
    columns[2].metric("Bug terbuka", sum(item.get("status") == "open" for item in bugs))
    columns[3].metric("Sumber riset", len(research))

    st.subheader("Test results")
    if not tests:
        st.info("Belum ada test yang dijalankan.")
    for index, test in enumerate(tests):
        title = f"{status_label(test.get('status'))} · {command_label(test.get('command'))}"
        with st.expander(title, expanded=False):
            st.write(f"Exit code: {test.get('exit_code') if test.get('exit_code') is not None else '-'}")
            st.write(f"Durasi: {duration_label(test.get('duration_ms'))}")
            st.code(test.get("output") or "Tidak ada output.", language="text")

    st.subheader("Bugs")
    if bugs:
        for bug in bugs:
            with st.expander(f"[{str(bug.get('severity')).upper()}] {bug.get('title')}", expanded=False):
                st.write(bug.get("description"))
                st.write(f"Status: {status_label(bug.get('status'))}")
                if bug.get("file_path"):
                    st.write(f"File: `{bug['file_path']}`")
    else:
        st.info("Tidak ada bug tercatat.")

    st.subheader("Research")
    if research:
        for item in research:
            st.write(f"**{item.get('title')}**")
            if item.get("url"):
                st.write(item["url"])
            st.write((item.get("content") or "")[:1000])
            st.divider()
    else:
        st.info("Belum ada sumber riset. Tavily dapat dikonfigurasi pada halaman Providers.")


def render_release(project_id: str) -> None:
    release = project_release(project_id)
    gate = release.get("quality_gate") or {}
    st.subheader("Status rilis")
    st.write(status_label(gate.get("status") or release.get("status")))
    checks = gate.get("checks") or {}
    if checks:
        st.dataframe(
            [{"check": str(key).replace("_", " ").title(), "status": "PASS" if value else "FAIL"} for key, value in checks.items()],
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("Quality gate belum tersedia.")

    if st.button("Siapkan source ZIP", key=f"aogi_zip_{project_id}"):
        try:
            response = download_project(project_id)
            st.download_button(
                "Download source ZIP",
                data=response.body,
                file_name=f"{project_id}-source.zip",
                mime="application/zip",
                key=f"aogi_download_{project_id}",
            )
        except Exception as exc:  # noqa: BLE001 - archive failures are shown inline
            st.error(f"Gagal membuat ZIP: {exc}")

    limitations = gate.get("limitations") or []
    if limitations:
        st.subheader("Keterbatasan")
        for item in limitations:
            st.write(f"- {item}")
    st.info("Push GitHub dan deployment eksternal tidak dilakukan otomatis oleh AOGI.Build.")


def render_provider_models(provider_id: str) -> None:
    if st.button("Muat model", key=f"aogi_models_{provider_id}"):
        try:
            result = provider_models(provider_id)
            st.session_state[f"aogi_models_{provider_id}"] = result.get("models") or []
            st.success(f"{len(result.get('models') or [])} model dimuat.")
        except Exception as exc:  # noqa: BLE001 - provider errors are shown inline
            st.error(f"Gagal memuat model: {exc}")
    models = st.session_state.get(f"aogi_models_{provider_id}") or []
    if models:
        st.dataframe(models, hide_index=True, width="stretch")


def render_providers() -> None:
    st.header("Providers & routing")
    st.caption("API key dapat dimuat otomatis dari Streamlit Secrets dan disimpan terenkripsi oleh backend.")
    secrets_summary = st.session_state.get("aogi_secrets_summary") or {}
    secret_providers = set(secrets_summary.get("providers") or [])
    if secret_providers:
        st.success("API key dari Secrets: " + ", ".join(sorted(secret_providers)))
    else:
        st.info("Belum ada API key dari Streamlit Secrets. Isi Secrets atau gunakan konfigurasi manual opsional di bawah.")

    with st.expander("Contoh Streamlit Secrets", expanded=False):
        st.code(
            '''[providers.gemini]
api_key = "ISI_GEMINI_API_KEY"

[providers.nvidia]
api_key = "ISI_NVIDIA_API_KEY"

# Opsional: routing juga bisa disimpan di Secrets.
[routes.reasoning]
provider = "gemini"
model = "gemini-2.0-flash"

[routes.coding]
provider = "gemini"
model = "gemini-2.0-flash"

[routes.review]
provider = "gemini"
model = "gemini-2.0-flash"

[routes.general]
provider = "gemini"
model = "gemini-2.0-flash"''',
            language="toml",
        )
        st.caption("Jangan commit file secrets.toml ke GitHub.")

    payload = list_providers()
    providers = payload.get("providers") or []
    routes = payload.get("routes") or {}

    for provider in providers:
        provider_id = provider["id"]
        with st.expander(f"{provider['name']} · {status_label(provider.get('status'))}", expanded=False):
            st.write(f"Status key: {'terkonfigurasi' if provider.get('configured') else 'belum dikonfigurasi'}")
            if provider.get("key_hint"):
                st.write(f"Key hint: `{provider['key_hint']}`")
            if provider.get("capabilities"):
                st.write("Capabilities: " + ", ".join(provider["capabilities"]))

            if provider_id in secret_providers:
                st.success("API key dikelola melalui Streamlit Secrets. Tidak perlu input manual.")
            else:
                with st.expander("Konfigurasi manual (opsional)", expanded=False):
                    api_key = st.text_input("API key", type="password", key=f"aogi_key_{provider_id}")
                    enabled = st.checkbox("Enabled", value=bool(provider.get("enabled", True)), key=f"aogi_enabled_{provider_id}")
                    columns = st.columns(2)
                    if columns[0].button("Simpan", key=f"aogi_save_{provider_id}", width="stretch"):
                        try:
                            update_provider(
                                provider_id,
                                ProviderUpdate(api_key=api_key.strip() or None, enabled=enabled),
                            )
                            st.success("Provider disimpan.")
                            st.rerun()
                        except Exception as exc:  # noqa: BLE001 - provider errors are shown inline
                            st.error(f"Gagal menyimpan provider: {exc}")
                    if columns[1].button("Hapus key", key=f"aogi_clear_{provider_id}", width="stretch"):
                        try:
                            update_provider(
                                provider_id,
                                ProviderUpdate(api_key=None, enabled=enabled, clear_key=True),
                            )
                            st.success("API key dihapus.")
                            st.rerun()
                        except Exception as exc:  # noqa: BLE001 - provider errors are shown inline
                            st.error(f"Gagal menghapus key: {exc}")

            columns = st.columns(2)
            if columns[0].button("Test koneksi", key=f"aogi_test_{provider_id}", width="stretch"):
                try:
                    result = test_provider(provider_id)
                    if result.get("status") == "connected":
                        st.success(f"Terhubung. {result.get('model_count', result.get('result_count', 0))} model/result.")
                    else:
                        st.error(result.get("error") or "Koneksi gagal.")
                except Exception as exc:  # noqa: BLE001 - provider errors are shown inline
                    st.error(f"Test koneksi gagal: {exc}")
            if columns[1].button("Refresh status", key=f"aogi_refresh_{provider_id}", width="stretch"):
                st.rerun()
            if provider_id != "tavily":
                render_provider_models(provider_id)

    st.divider()
    st.subheader("Capability routing")
    if secrets_summary.get("routes"):
        st.info("Routing dimuat dari Streamlit Secrets. Ubah konfigurasi di Secrets lalu restart app.")
        st.json(routes)
    else:
        chat_providers = [item for item in providers if item["id"] != "tavily"]
        provider_ids = [item["id"] for item in chat_providers]
        provider_names = {item["id"]: item["name"] for item in chat_providers}
        next_routes: dict[str, dict[str, Any]] = {}
        for capability in CAPABILITIES:
            current = routes.get(capability) or {}
            fallback = (current.get("fallbacks") or [{}])[0]
            columns = st.columns(4)
            provider_id = columns[0].selectbox(
                "Provider",
                options=[""] + provider_ids,
                index=([""] + provider_ids).index(current.get("provider") or ""),
                format_func=lambda value: provider_names.get(value, "Tidak dipilih"),
                key=f"aogi_route_provider_{capability}",
            )
            model = columns[1].text_input("Model", value=current.get("model") or "", key=f"aogi_route_model_{capability}")
            fallback_provider = columns[2].selectbox(
                "Fallback provider",
                options=[""] + provider_ids,
                index=([""] + provider_ids).index(fallback.get("provider") or ""),
                format_func=lambda value: provider_names.get(value, "Tidak dipilih"),
                key=f"aogi_route_fallback_provider_{capability}",
            )
            fallback_model = columns[3].text_input(
                "Fallback model",
                value=fallback.get("model") or "",
                key=f"aogi_route_fallback_model_{capability}",
            )
            st.caption(capability)
            if model:
                next_routes[capability] = {
                    "provider": provider_id,
                    "model": model.strip(),
                    "fallbacks": [{"provider": fallback_provider, "model": fallback_model.strip()}] if fallback_model else [],
                }
        if st.button("Simpan routing", type="primary"):
            try:
                update_routes(RouteUpdate(routes=next_routes))
                st.success("Routing model disimpan.")
                st.rerun()
            except Exception as exc:  # noqa: BLE001 - route validation errors are shown inline
                st.error(f"Gagal menyimpan routing: {exc}")

    st.divider()
    st.subheader("Provider usage")
    usage = provider_usage()
    aggregate = usage.get("aggregate") or []
    if aggregate:
        st.dataframe(aggregate, hide_index=True, width="stretch")
    else:
        st.info("Belum ada usage provider.")


def render_dashboard() -> None:
    projects = list_projects()
    if not projects:
        st.info("Belum ada proyek. Buat proyek pertama dari halaman **Proyek baru**.")
        return

    selected_id = st.session_state.get("aogi_selected_project")
    if selected_id not in {item["id"] for item in projects}:
        selected_id = projects[0]["id"]
        st.session_state["aogi_selected_project"] = selected_id

    selected = next(item for item in projects if item["id"] == selected_id)
    chosen = st.selectbox(
        "Pilih proyek",
        options=projects,
        index=projects.index(selected),
        format_func=project_label,
        key="aogi_project_select",
    )
    if chosen["id"] != selected_id:
        st.session_state["aogi_selected_project"] = chosen["id"]
        st.rerun()

    project_id = chosen["id"]
    project = get_project(project_id)
    st.header(project["name"])
    st.caption(f"{project['target']} · Run {project['run_id']} · {status_label(project['status'])}")
    if project.get("error"):
        st.error(project["error"])

    render_project_controls(project_id, project)
    tasks = project_tasks(project_id)
    tabs = st.tabs(["Ringkasan", "Activity", "Files", "Testing", "Release"])
    with tabs[0]:
        render_overview(project, tasks)
    with tabs[1]:
        render_activity(project_id)
    with tabs[2]:
        render_files(project_id)
    with tabs[3]:
        render_testing(project_id)
    with tabs[4]:
        render_release(project_id)


def main() -> None:
    load_streamlit_secrets()
    st.title("AOGI.Build")
    st.caption("Autonomous AI Software Engineering Platform · Streamlit Console")
    st.warning(
        "Streamlit Community Cloud menggunakan filesystem sementara. Database dan workspace dapat hilang saat app restart. "
        "Jangan expose aplikasi publik tanpa autentikasi karena API key provider tersimpan di backend."
    )
    page = render_system_status()
    if page == "Proyek baru":
        render_new_project()
    elif page == "Providers":
        render_providers()
    else:
        render_dashboard()


if __name__ == "__main__":
    main()
