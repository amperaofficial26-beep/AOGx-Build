"""Panel tautan repositori: state sesi, dialog token, dan aksi composer.

Dipisah dari ``app.py`` supaya perilaku pemilihan repo/branch dan pembuatan
branch kerja bisa diuji tanpa menjalankan seluruh halaman Streamlit.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import streamlit as st

from . import oauth as oauth_api
from . import repos as repo_api

REPO_STATE_KEY = "aogi_repo"
REPO_DIALOG_KEY = "aogi_repo_dialog"
OAUTH_STATE_KEY = "aogi_oauth_state"
OAUTH_VERIFIER_KEY = "aogi_oauth_verifier"
OAUTH_HOST_KEY = "aogi_oauth_host"
OAUTH_URL_KEY = "aogi_oauth_url"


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
        return repo_api.token_from_secrets(host, _secrets())
    except Exception:  # noqa: BLE001 - tidak semua deployment punya secrets
        return ""


def repo_secret_base_url() -> str:
    try:
        return repo_api.gitlab_base_url(_secrets())
    except Exception:  # noqa: BLE001
        return ""


def _secrets() -> Mapping[str, Any]:
    try:
        # dict() memaksa pembacaan: st.secrets melempar error saat diakses bila
        # tidak ada secrets.toml, bukan saat atribut diambil.
        return dict(st.secrets)
    except Exception:  # noqa: BLE001 - lokal tanpa secrets tetap boleh jalan
        return {}


def _headers() -> Mapping[str, str]:
    try:
        return dict(st.context.headers)
    except Exception:  # noqa: BLE001 - mode uji tanpa request context
        return {}


def oauth_status(host: str) -> dict[str, Any]:
    """Apakah OAuth host ini siap dipakai (client id/secret + redirect URI)."""
    config = oauth_api.client_config(host, _secrets())
    redirect = oauth_api.redirect_uri(_secrets(), _headers())
    config["redirect"] = redirect
    config["ready"] = bool(config["configured"] and redirect)
    return config


def start_oauth(host: str) -> str:
    """Siapkan state + PKCE lalu kembalikan URL halaman otorisasi provider."""
    status = oauth_status(host)
    if not status["ready"]:
        return ""
    state = oauth_api.new_state()
    verifier, challenge = oauth_api.pkce_pair()
    try:
        url = oauth_api.authorization_url(
            host,
            client_id=str(status["client_id"]),
            redirect=str(status["redirect"]),
            state=state,
            code_challenge=challenge,
            base_url=str(status["base_url"]),
            scope=str(status["scope"]),
        )
    except oauth_api.OAuthError as exc:
        repo_state()["note"] = str(exc)
        return ""
    st.session_state[OAUTH_STATE_KEY] = state
    st.session_state[OAUTH_VERIFIER_KEY] = verifier
    st.session_state[OAUTH_HOST_KEY] = host
    st.session_state[OAUTH_URL_KEY] = url
    return url


def oauth_start_url(host: str) -> str:
    """URL otorisasi yang sudah tersimpan, atau mulai percobaan baru."""
    url = st.session_state.get(OAUTH_URL_KEY)
    if url and st.session_state.get(OAUTH_HOST_KEY) == host:
        return str(url)
    return start_oauth(host)


def clear_oauth_attempt() -> None:
    for key in (OAUTH_STATE_KEY, OAUTH_VERIFIER_KEY, OAUTH_HOST_KEY, OAUTH_URL_KEY):
        st.session_state.pop(key, None)


def complete_oauth(params: Mapping[str, Any] | None) -> bool:
    """Tangani callback ``?code=..&state=..`` dan simpan akun di sesi."""
    data = oauth_api.parse_callback(params)
    state = repo_state()
    pending = str(st.session_state.get(OAUTH_STATE_KEY) or "")
    if not data:
        return False
    if not pending or data.get("state") != pending:
        state["note"] = (
            "State OAuth tidak cocok. Otorisasi diabaikan demi keamanan — mulai ulang dari ikon tautan."
        )
        # Callback asing tidak boleh menghapus percobaan OAuth yang masih sah.
        return False
    if data.get("error"):
        state["note"] = (
            f"Otorisasi dibatalkan atau ditolak: {data.get('error_description') or data['error']}. "
            "Coba nyalakan toggle lagi."
        )
        clear_oauth_attempt()
        try:
            st.query_params.clear()
        except Exception:  # noqa: BLE001
            pass
        return False
    if not data.get("code"):
        return False
    host = str(st.session_state.get(OAUTH_HOST_KEY) or state.get("host") or "github")
    status = oauth_status(host)
    try:
        token = oauth_api.exchange_code(
            host,
            client_id=str(status["client_id"]),
            client_secret=str(status["client_secret"]),
            code=str(data["code"]),
            redirect=str(status["redirect"]),
            code_verifier=str(st.session_state.get(OAUTH_VERIFIER_KEY) or "") or None,
            base_url=str(status["base_url"]),
        )
        ok = connect_repo(host, token, base_url=str(status["base_url"]))
    except oauth_api.OAuthError as exc:
        state["note"] = f"Otorisasi gagal: {exc}"
        ok = False
    except Exception as exc:  # noqa: BLE001 - jangan sampai callback mematikan halaman
        state["note"] = f"Otorisasi gagal: {exc}"
        ok = False
    clear_oauth_attempt()
    try:
        st.query_params.clear()
    except Exception:  # noqa: BLE001 - AppTest/bare mode tanpa query params
        pass
    return ok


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
    clear_oauth_attempt()
    st.session_state[REPO_STATE_KEY] = {**repo_state(), "token": "", "login": "", "repos": [], "repo": "", "branches": [], "base_branch": "", "new_branch": "", "note": "Akun repositori diputuskan dari sesi ini."}


@st.dialog("Tautkan repositori")
def repo_connect_dialog() -> None:
    state = repo_state()
    st.markdown("#### Connections")
    st.caption("Nyalakan toggle untuk membuka halaman otorisasi resmi — tanpa menempel token.")
    oauth_ready = False
    for host, label in (("github", "GitHub"), ("gitlab", "GitLab")):
        status = oauth_status(host)
        oauth_ready = oauth_ready or bool(status["ready"])
        connected_here = repo_connected() and str(state.get("host")) == host
        left, right = st.columns([4, 1], vertical_alignment="center")
        with left:
            st.markdown(f"**{label}**" + (f" · `{state.get('login')}`" if connected_here else ""))
        with right:
            value = st.toggle(
                label,
                value=connected_here,
                key=f"oauth-toggle-{host}",
                label_visibility="collapsed",
                disabled=not status["ready"],
            )
        if not status["ready"]:
            st.caption(
                f"OAuth {label} belum aktif di deployment ini. Isi `{oauth_api.CLIENT_ID_KEYS[host][0]}` dan "
                f"`{oauth_api.CLIENT_SECRET_KEYS[host][0]}` di Streamlit secrets, lalu daftarkan redirect URI "
                f"`{status['redirect'] or 'https://domain-aplikasi/'}` sebagai callback OAuth app."
            )
        elif value and not connected_here:
            url = oauth_start_url(host)
            if url:
                st.session_state.pop(REPO_DIALOG_KEY, None)
                st.rerun(scope="app")
        elif connected_here and not value:
            disconnect_repo()
            st.rerun()
    st.divider()
    with st.expander("Pakai token manual (cadangan)", expanded=not oauth_ready):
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
        # URL + CSRF state only: never send client_secret, token or PKCE verifier.
        "oauth_url": str(st.session_state.get(OAUTH_URL_KEY) or ""),
        "oauth_host": str(st.session_state.get(OAUTH_HOST_KEY) or ""),
        "oauth_state": str(st.session_state.get(OAUTH_STATE_KEY) or ""),
        "oauth_unavailable": bool(st.session_state.get(REPO_DIALOG_KEY) and not st.session_state.get(OAUTH_URL_KEY)),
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
    elif action == "authorize":
        host = "gitlab" if str(submission.get("host")) == "gitlab" else "github"
        state["host"] = host
        if oauth_status(host)["ready"]:
            start_oauth(host)
        else:
            state["note"] = (
                f"OAuth {repo_api.host_label(host)} belum aktif di deployment ini. "
                "Gunakan token manual, atau isi client id/secret OAuth di Streamlit secrets."
            )
            st.session_state[REPO_DIALOG_KEY] = True
        st.rerun()
    elif action == "oauth_callback":
        params = submission.get("params")
        if isinstance(params, dict):
            complete_oauth(params)
        st.rerun()
    elif action == "cancel_oauth":
        clear_oauth_attempt()
        state["note"] = "Otorisasi dibatalkan. Nyalakan toggle untuk mencoba lagi."
        st.rerun()
    elif action == "disconnect":
        disconnect_repo()
        st.rerun()
    elif action == "clear_repo":
        state.update({"repo": "", "branches": [], "base_branch": "", "new_branch": "", "note": "Pilihan repositori dihapus. Akun tetap terhubung."})
        st.rerun()
    elif not repo_connected():
        state["note"] = "Hubungkan akun GitHub atau GitLab lebih dulu lewat ikon tautan."
        st.rerun()
    elif action == "refresh_repos":
        try:
            repositories = repo_api.list_repositories(
                str(state.get("host") or "github"), str(state.get("token") or ""),
                base_url=str(state.get("base_url") or "") or None,
            )
            state["repos"] = repositories
            state["note"] = f"Daftar repositori diperbarui · {len(repositories)} repo terbaca."
        except Exception as exc:  # noqa: BLE001 - jangan hilangkan akun/daftar lama
            state["note"] = f"Gagal memperbarui repositori: {exc}"
        st.rerun()
    elif action == "pick_repo":
        repo = str(submission.get("repo") or "").strip()
        if not repo:
            return True
        state["repo"] = repo
        state["new_branch"] = ""
        default = next((item.get("default_branch") for item in state.get("repos") or [] if item.get("value") == repo), "main")
        state["base_branch"] = str(default or "main")
        try:
            branches = repo_api.list_branches(
                str(state.get("host") or "github"),
                str(state.get("token") or ""),
                repo,
                base_url=str(state.get("base_url") or "") or None,
            )
            state["note"] = f"Repo {repo} dipilih · {len(branches)} branch terbaca."
        except Exception as exc:  # noqa: BLE001 - tetap bisa lanjut dengan branch default
            branches = []
            state["note"] = f"Branch {repo} tidak terbaca: {exc}. Memakai {state['base_branch']}."
        # Branch default repo ditaruh paling atas supaya mudah dipilih ulang.
        ordered = [state["base_branch"], *[name for name in branches if name != state["base_branch"]]]
        state["branches"] = ordered
        st.rerun()
    elif action == "pick_branch":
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
