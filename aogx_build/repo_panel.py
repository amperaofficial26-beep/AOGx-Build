"""Panel tautan repositori: state sesi, dialog token, dan aksi composer.

Dipisah dari ``app.py`` supaya perilaku pemilihan repo/branch dan pembuatan
branch kerja bisa diuji tanpa menjalankan seluruh halaman Streamlit.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from . import repos as repo_api

REPO_STATE_KEY = "aogi_repo"
REPO_DIALOG_KEY = "aogi_repo_dialog"
REPO_STEPS = (
    "1. Buka GitHub → **Settings → Developer settings → Personal access tokens → Tokens (classic)** "
    "→ *Generate new token*, centang scope `repo` (atau `public_repo` untuk repo publik).\n"
    "2. Untuk GitLab: **Preferences → Access tokens** → centang `api` (atau `read_repository` + `write_repository`) "
    "dan `read_api`.\n"
    "3. Tempel token di kolom bawah, lalu tekan **Simpan & uji koneksi**.\n"
    "4. Setelah terhubung, pilih repositori dan branch di atas kolom chat; branch kerja baru "
    "(`aogi/...`) dibuat otomatis saat build dimulai.\n\n"
    "Token hanya disimpan di memori sesi browser ini, tidak ditulis ke disk, dan tidak pernah dikirim ke model AI. "
    "Kalau aplikasi di-deploy (mis. Streamlit Cloud), simpan token di **Streamlit secrets** "
    "sebagai `GITHUB_TOKEN` atau `GITLAB_TOKEN` supaya langsung terbaca."
)


def repo_state() -> dict[str, Any]:
    state = st.session_state.get(REPO_STATE_KEY)
    if not isinstance(state, dict):
        state = {
            "host": "github",
            "token": "",
            "login": "",
            "base_url": "",
            "repos": [],
            "repo": "",
            "branches": [],
            "base_branch": "",
            "new_branch": "",
            "note": "",
        }
        st.session_state[REPO_STATE_KEY] = state
    return state


def repo_connected() -> bool:
    state = repo_state()
    return bool(state.get("token") and state.get("login"))


def repo_secret_token(host: str) -> str:
    try:
        return repo_api.token_from_secrets(host, st.secrets)
    except Exception:  # noqa: BLE001 - tidak semua deployment punya secrets
        return ""


def repo_secret_base_url() -> str:
    try:
        return repo_api.gitlab_base_url(st.secrets)
    except Exception:  # noqa: BLE001
        return ""


def connect_repo(host: str, token: str, *, base_url: str = "") -> bool:
    """Uji token lalu simpan akun + daftar repo di sesi. True bila berhasil."""
    state = repo_state()
    token = str(token or "").strip()
    try:
        account = repo_api.verify(host, token, base_url=base_url or None)
        repositories = repo_api.list_repositories(host, token, base_url=base_url or None)
    except Exception as exc:  # noqa: BLE001 - pesan RepoError sudah ramah pengguna
        state["note"] = str(exc) or f"Gagal menautkan {repo_api.host_label(host)}."
        return False
    state.update(
        {
            "host": host,
            "token": token,
            "login": account.get("login") or "",
            "base_url": account.get("base_url") or base_url,
            "repos": repositories,
            "repo": "",
            "branches": [],
            "base_branch": "",
            "new_branch": "",
            "note": (
                f"{repo_api.host_label(host)} terhubung sebagai {state.get('login') or account.get('login')} "
                f"({repo_api.mask_token(token)}) · {len(repositories)} repo terbaca."
            ),
        }
    )
    st.session_state.pop(REPO_DIALOG_KEY, None)
    return True


def disconnect_repo() -> None:
    st.session_state[REPO_STATE_KEY] = {**repo_state(), "token": "", "login": "", "repos": [], "repo": "", "branches": [], "base_branch": "", "new_branch": "", "note": "Akun repositori diputuskan dari sesi ini."}


@st.dialog("Tautkan repositori")
def repo_connect_dialog() -> None:
    state = repo_state()
    options = ["GitHub", "GitLab"]
    default = 0 if str(state.get("host") or "github") != "gitlab" else 1
    choice = st.radio("Layanan", options, index=default, horizontal=True)
    host = "github" if choice == "GitHub" else "gitlab"
    token = st.text_input(
        f"Personal access token {repo_api.host_label(host)}",
        type="password",
        placeholder="ghp_… / glpat-…",
        help="Token hanya disimpan di sesi ini dan tidak pernah ditampilkan utuh.",
    )
    base_url = ""
    if host == "gitlab":
        base_url = st.text_input(
            "URL GitLab (opsional)",
            value=str(state.get("base_url") or "") if state.get("host") == "gitlab" else "",
            placeholder="https://gitlab.com",
        )
    st.markdown(REPO_STEPS)
    if st.button("Simpan & uji koneksi", type="primary", key="repo-connect-save"):
        if not token.strip():
            st.warning("Token masih kosong.")
        else:
            with st.spinner(f"Menghubungi {repo_api.host_label(host)}…"):
                ok = connect_repo(host, token, base_url=base_url.strip())
            if ok:
                st.rerun()
            else:
                st.error(state.get("note") or "Token tidak dapat dipakai.")
    secret = repo_secret_token(host)
    if secret:
        st.caption("Token juga terdeteksi di Streamlit secrets — bisa dipakai tanpa menempel ulang.")
        if st.button("Gunakan token dari secrets", key="repo-connect-secrets"):
            with st.spinner(f"Menghubungi {repo_api.host_label(host)}…"):
                ok = connect_repo(host, secret, base_url=base_url.strip() or repo_secret_base_url())
            if ok:
                st.rerun()
            else:
                st.error(state.get("note") or "Token di secrets tidak dapat dipakai.")
    if state.get("note"):
        st.caption(state["note"])


def repo_composer_props() -> dict[str, Any]:
    state = repo_state()
    return {
        "repo_connected": repo_connected(),
        "repo_host": repo_api.host_label(state.get("host") or "github"),
        "repo_login": str(state.get("login") or ""),
        "repo_options": [str(item.get("value")) for item in (state.get("repos") or []) if item.get("value")],
        "repo_selected": str(state.get("repo") or ""),
        "branch_options": [str(item) for item in (state.get("branches") or [])],
        "branch_selected": str(state.get("base_branch") or ""),
        "new_branch": str(state.get("new_branch") or ""),
        "repo_note": str(state.get("note") or ""),
    }


def handle_repo_action(submission: dict[str, Any]) -> bool:
    """Aksi dari ikon tautan / pemilih repo-branch di composer. True bila ditangani."""
    action = str(submission.get("action") or "")
    if not action:
        return False
    state = repo_state()
    if action == "connect":
        state["host"] = "gitlab" if str(submission.get("host")) == "gitlab" else "github"
        st.session_state[REPO_DIALOG_KEY] = True
        st.rerun()
    if action == "disconnect":
        disconnect_repo()
        st.rerun()
    if not repo_connected():
        state["note"] = "Hubungkan akun GitHub atau GitLab lebih dulu lewat ikon tautan."
        st.rerun()
    host = str(state.get("host") or "github")
    token = str(state.get("token") or "")
    base_url = str(state.get("base_url") or "") or None
    if action == "pick_repo":
        repo = str(submission.get("repo") or "").strip()
        if not repo:
            return True
        state["repo"] = repo
        state["new_branch"] = ""
        default = next((item.get("default_branch") for item in state.get("repos") or [] if item.get("value") == repo), "main")
        state["base_branch"] = str(default or "main")
        try:
            branches = repo_api.list_branches(host, token, repo, base_url=base_url)
            state["note"] = f"Repo {repo} dipilih · {len(branches)} branch terbaca."
        except Exception as exc:  # noqa: BLE001 - tetap bisa lanjut dengan branch default
            branches = []
            state["note"] = f"Branch {repo} tidak terbaca: {exc}. Memakai {state['base_branch']}."
        # Branch default repo ditaruh paling atas supaya mudah dipilih ulang.
        ordered = [state["base_branch"], *[name for name in branches if name != state["base_branch"]]]
        state["branches"] = ordered
        st.rerun()
    if action == "pick_branch":
        branch = str(submission.get("branch") or "").strip()
        if branch:
            state["base_branch"] = branch
            state["new_branch"] = ""
            state["note"] = f"Branch sumber: {branch}. Branch kerja baru dibuat otomatis saat build dimulai."
        st.rerun()
    return True


def create_project_branch(project: dict[str, Any]) -> str:
    """Buat branch kerja `aogi/...` di repo terpilih. Gagal tidak menggagalkan build."""
    state = repo_state()
    if not (repo_connected() and state.get("repo")):
        return ""
    branch = repo_api.branch_name(str(project.get("name") or "build"))
    try:
        repo_api.create_branch(
            str(state.get("host") or "github"),
            str(state.get("token") or ""),
            str(state["repo"]),
            branch,
            source=str(state.get("base_branch") or "main"),
            base_url=str(state.get("base_url") or "") or None,
        )
    except Exception as exc:  # noqa: BLE001 - jangan hentikan build karena repo
        state["note"] = f"Branch baru gagal dibuat: {exc}"
        return ""
    state["new_branch"] = branch
    state["note"] = f"Branch baru {branch} dibuat dari {state.get('base_branch') or 'main'}."
    return branch
