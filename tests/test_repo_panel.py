from __future__ import annotations

from pathlib import Path

import streamlit.components.v1 as components
from streamlit.testing.v1 import AppTest

from aogx_build import repos

ROOT = Path(__file__).resolve().parents[1]

CONNECTED_STATE = {
    "host": "github",
    "token": "ghp_rahasia1234",
    "login": "ampera",
    "base_url": repos.GITHUB_API,
    "repos": [
        {"value": "ampera/kasir", "default_branch": "main", "private": "tidak"},
        {"value": "ampera/kalkulator", "default_branch": "dev", "private": "tidak"},
    ],
    "repo": "",
    "branches": [],
    "base_branch": "",
    "new_branch": "",
    "note": "",
}


def _panel_script(body: str) -> str:
    return (
        "import streamlit as st\n"
        "from aogx_build import repos\n"
        "from aogx_build.repo_panel import create_project_branch, repo_composer_props, handle_repo_action\n"
        "if not st.session_state.get('_ran'):\n"
        "    st.session_state['_ran'] = True\n"
        f"{body}\n"
    )


def test_create_project_branch_sets_new_branch(monkeypatch):
    calls: list[dict] = []

    def fake_create(host, token, repo, branch, *, source, base_url=None):
        calls.append({"host": host, "repo": repo, "branch": branch, "source": source})
        return {"repo": repo, "branch": branch, "source": source}

    monkeypatch.setattr(repos, "create_branch", fake_create)
    app = AppTest.from_string(
        _panel_script(
            "st.session_state['out'] = create_project_branch({'name': 'Kalkulator'})\n"
            "st.session_state['props'] = repo_composer_props()\n"
        ),
        default_timeout=30,
    )
    app.session_state["aogi_repo"] = {**CONNECTED_STATE, "repo": "ampera/kalkulator", "base_branch": "dev"}

    app.run()

    assert not app.exception
    branch = app.session_state["out"]
    assert branch.startswith("aogi/kalkulator-")
    assert calls == [
        {"host": "github", "repo": "ampera/kalkulator", "branch": branch, "source": "dev"}
    ]
    assert app.session_state["aogi_repo"]["new_branch"] == branch
    # Composer menerima branch baru supaya bisa menampilkannya di atas kolom input.
    assert app.session_state["props"]["new_branch"] == branch
    assert "Branch baru" in app.session_state["aogi_repo"]["note"]


def test_create_project_branch_failure_does_not_stop_build(monkeypatch):
    def fake_create(*args, **kwargs):
        raise repos.RepoError("GitHub menolak token ini (401).")

    monkeypatch.setattr(repos, "create_branch", fake_create)
    app = AppTest.from_string(
        _panel_script("st.session_state['out'] = create_project_branch({'name': 'Kasir'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_repo"] = {**CONNECTED_STATE, "repo": "ampera/kasir", "base_branch": "main"}

    app.run()

    assert not app.exception
    assert app.session_state["out"] == ""
    assert "Branch baru gagal dibuat" in app.session_state["aogi_repo"]["note"]
    assert "401" in app.session_state["aogi_repo"]["note"]


def test_create_project_branch_skipped_without_selected_repo(monkeypatch):
    def fake_create(*args, **kwargs):  # pragma: no cover - tidak boleh dipanggil
        raise AssertionError("create_branch tidak boleh dipanggil tanpa repo terpilih")

    monkeypatch.setattr(repos, "create_branch", fake_create)
    app = AppTest.from_string(
        _panel_script("st.session_state['out'] = create_project_branch({'name': 'Kasir'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_repo"] = dict(CONNECTED_STATE)

    app.run()

    assert not app.exception
    assert app.session_state["out"] == ""


def test_repo_props_stay_empty_before_account_connected():
    app = AppTest.from_string(
        _panel_script("st.session_state['props'] = repo_composer_props()\n"),
        default_timeout=30,
    )

    app.run()

    props = app.session_state["props"]
    assert props["repo_connected"] is False
    assert props["repo_options"] == []
    assert props["branch_options"] == []
    assert props["new_branch"] == ""


def test_pick_repo_loads_branches_and_default_branch(monkeypatch):
    def fake_branches(host, token, repo, *, base_url=None, limit=100):
        return ["main", "dev", "fitur-x"]

    monkeypatch.setattr(repos, "list_branches", fake_branches)
    # st.rerun diganti no-op: pipa rerun Streamlit sudah diuji di tes lain.
    monkeypatch.setattr("streamlit.rerun", lambda *args, **kwargs: None)
    app = AppTest.from_string(
        _panel_script("handle_repo_action({'action': 'pick_repo', 'repo': 'ampera/kalkulator'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_repo"] = dict(CONNECTED_STATE)

    app.run()

    assert not app.exception
    state = app.session_state["aogi_repo"]
    assert state["repo"] == "ampera/kalkulator"
    assert state["base_branch"] == "dev"  # default branch repo yang dipilih
    assert state["branches"] == ["dev", "main", "fitur-x"]


def test_pick_branch_records_source_branch(monkeypatch):
    monkeypatch.setattr("streamlit.rerun", lambda *args, **kwargs: None)
    app = AppTest.from_string(
        _panel_script("handle_repo_action({'action': 'pick_branch', 'branch': 'fitur-x'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_repo"] = {**CONNECTED_STATE, "repo": "ampera/kasir", "branches": ["main", "fitur-x"], "base_branch": "main"}

    app.run()

    assert app.session_state["aogi_repo"]["base_branch"] == "fitur-x"
    assert "build dimulai" in app.session_state["aogi_repo"]["note"]


def test_connect_action_opens_dialog_for_chosen_host(monkeypatch):
    monkeypatch.setattr("streamlit.rerun", lambda *args, **kwargs: None)
    app = AppTest.from_string(
        _panel_script("handle_repo_action({'action': 'connect', 'host': 'gitlab'})\n"),
        default_timeout=30,
    )

    app.run()

    assert not app.exception
    assert app.session_state["aogi_repo_dialog"] is True
    assert app.session_state["aogi_repo"]["host"] == "gitlab"


def test_disconnect_action_clears_token(monkeypatch):
    monkeypatch.setattr("streamlit.rerun", lambda *args, **kwargs: None)
    app = AppTest.from_string(
        _panel_script("handle_repo_action({'action': 'disconnect'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_repo"] = dict(CONNECTED_STATE)

    app.run()

    state = app.session_state["aogi_repo"]
    assert state["token"] == "" and state["login"] == ""
    assert state["repos"] == []


def test_composer_receives_repo_props_when_connected(monkeypatch):
    """Setelah akun terhubung, komposer harus menerima daftar repo + branch."""
    captured: dict[str, object] = {}
    original = components.declare_component

    def spy(name: str, path: str | None = None, **kwargs: object) -> object:
        func = original(name, path=path, **kwargs)

        def wrapper(*args: object, **kwargs2: object) -> object:
            captured.update(kwargs2)
            return func(*args, **kwargs2)

        return wrapper

    monkeypatch.setattr(components, "declare_component", spy)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30)
    app.session_state["aogi_repo"] = {
        **CONNECTED_STATE,
        "repo": "ampera/kalkulator",
        "branches": ["dev", "main"],
        "base_branch": "dev",
        "new_branch": "aogi/kalkulator-1210-1445",
    }
    app.run()

    assert not app.exception
    assert captured["repo_connected"] is True
    assert captured["repo_options"] == ["ampera/kasir", "ampera/kalkulator"]
    assert captured["repo_selected"] == "ampera/kalkulator"
    assert captured["branch_options"] == ["dev", "main"]
    assert captured["new_branch"] == "aogi/kalkulator-1210-1445"


def test_composer_repo_action_is_routed_not_treated_as_message(monkeypatch):
    """Aksi pemilih repo tidak boleh dikirim ke chat sebagai pesan pengguna."""
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()

    app.session_state["aogx_composer"] = {"id": "repo-action-1", "action": "connect", "host": "github"}
    app.run()

    assert not app.exception
    assert app.session_state["aogi_messages"] == []
    assert app.session_state["aogi_repo_dialog"] is True


OAUTH_SECRETS = {
    "GITHUB_CLIENT_ID": "cid-github",
    "GITHUB_CLIENT_SECRET": "sec-github",
    "GITLAB_CLIENT_ID": "cid-gitlab",
    "GITLAB_CLIENT_SECRET": "sec-gitlab",
    "AOGI_APP_URL": "https://aogx-build.streamlit.app",
}


def _oauth_script(body: str) -> str:
    return _panel_script(
        "from aogx_build.repo_panel import complete_oauth, oauth_status, start_oauth\n" + body
    )


def test_oauth_status_ready_only_with_client_id_secret_and_app_url(monkeypatch):
    from aogx_build.repo_panel import oauth_status

    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: {})
    app = AppTest.from_string(_oauth_script("st.session_state['status'] = oauth_status('github')\n"), default_timeout=30)
    app.run()
    assert app.session_state["status"]["ready"] is False

    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    app = AppTest.from_string(_oauth_script("st.session_state['status'] = oauth_status('github')\n"), default_timeout=30)
    app.run()
    status = app.session_state["status"]
    assert status["ready"] is True
    assert status["redirect"] == "https://aogx-build.streamlit.app/"


def test_start_oauth_stores_state_pkce_and_url(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    app = AppTest.from_string(
        _oauth_script("st.session_state['url'] = start_oauth('github')\n"),
        default_timeout=30,
    )
    app.run()

    assert not app.exception
    url = app.session_state["url"]
    assert url.startswith("https://github.com/login/oauth/authorize?")
    assert "code_challenge_method=S256" in url
    assert f"state={app.session_state['aogi_oauth_state']}" in url
    assert app.session_state["aogi_oauth_host"] == "github"
    assert "aogi_oauth_autostart" not in app.session_state
    assert app.session_state["aogi_oauth_verifier"]


def test_start_oauth_without_configuration_returns_empty(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: {})
    app = AppTest.from_string(
        _oauth_script("st.session_state['url'] = start_oauth('gitlab')\n"),
        default_timeout=30,
    )
    app.run()

    assert app.session_state["url"] == ""
    assert "aogi_oauth_state" not in app.session_state


def test_complete_oauth_connects_account_without_manual_token(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    exchanged: dict[str, object] = {}

    def fake_exchange(host, *, client_id, client_secret, code, redirect, code_verifier=None, base_url=""):
        exchanged.update({"host": host, "client_id": client_id, "code": code, "redirect": redirect, "verifier": code_verifier})
        return "gho_token_oauth"

    monkeypatch.setattr(repos, "exchange_code", fake_exchange, raising=False)
    monkeypatch.setattr("aogx_build.oauth.exchange_code", fake_exchange)
    monkeypatch.setattr(repos, "verify", lambda host, token, base_url=None: {"login": "ampera", "base_url": "https://api.github.com"})
    monkeypatch.setattr(repos, "list_repositories", lambda host, token, base_url=None, limit=60: [{"value": "ampera/kasir", "default_branch": "main", "private": "tidak"}])

    app = AppTest.from_string(
        _oauth_script("st.session_state['ok'] = complete_oauth({'code': 'kode-1', 'state': 'st-1'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_oauth_state"] = "st-1"
    app.session_state["aogi_oauth_verifier"] = "verifier-1"
    app.session_state["aogi_oauth_host"] = "github"
    app.session_state["aogi_repo"] = {**CONNECTED_STATE, "token": "", "login": "", "repos": []}

    app.run()

    assert not app.exception
    assert app.session_state["ok"] is True
    state = app.session_state["aogi_repo"]
    assert state["token"] == "gho_token_oauth"
    assert state["login"] == "ampera"
    assert state["repos"][0]["value"] == "ampera/kasir"
    assert exchanged == {
        "host": "github",
        "client_id": "cid-github",
        "code": "kode-1",
        "redirect": "https://aogx-build.streamlit.app/",
        "verifier": "verifier-1",
    }
    # Percobaan OAuth dibersihkan supaya tidak diulang saat refresh.
    assert "aogi_oauth_state" not in app.session_state


def test_complete_oauth_rejects_state_mismatch(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    called: list[str] = []
    monkeypatch.setattr("aogx_build.oauth.exchange_code", lambda *a, **k: called.append("x") or "token")

    app = AppTest.from_string(
        _oauth_script("st.session_state['ok'] = complete_oauth({'code': 'kode-1', 'state': 'palsu'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_oauth_state"] = "st-asli"
    app.session_state["aogi_oauth_host"] = "github"

    app.run()

    assert app.session_state["ok"] is False
    assert called == []
    assert "State OAuth tidak cocok" in app.session_state["aogi_repo"]["note"]


def test_complete_oauth_handles_user_cancel(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    app = AppTest.from_string(
        _oauth_script("st.session_state['ok'] = complete_oauth({'error': 'access_denied', 'error_description': 'User denied', 'state': 'st-1'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_oauth_state"] = "st-1"

    app.run()

    assert app.session_state["ok"] is False
    assert "dibatalkan" in app.session_state["aogi_repo"]["note"]


def test_complete_oauth_reports_exchange_failure(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)

    def raise_error(*args, **kwargs):
        raise repos.RepoError("GitHub menolak token ini (401).")

    monkeypatch.setattr("aogx_build.oauth.exchange_code", raise_error)

    app = AppTest.from_string(
        _oauth_script("st.session_state['ok'] = complete_oauth({'code': 'kode-1', 'state': 'st-1'})\n"),
        default_timeout=30,
    )
    app.session_state["aogi_oauth_state"] = "st-1"
    app.session_state["aogi_oauth_verifier"] = "v"
    app.session_state["aogi_oauth_host"] = "github"

    app.run()

    assert app.session_state["ok"] is False
    assert "Otorisasi gagal" in app.session_state["aogi_repo"]["note"]
    assert "401" in app.session_state["aogi_repo"]["note"]


def test_authorize_action_opens_dialog_when_oauth_not_configured(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: {})
    monkeypatch.setattr("streamlit.rerun", lambda *args, **kwargs: None)
    app = AppTest.from_string(
        _panel_script("handle_repo_action({'action': 'authorize', 'host': 'gitlab'})\n"),
        default_timeout=30,
    )

    app.run()

    assert app.session_state["aogi_repo_dialog"] is True
    assert "OAuth GitLab belum aktif" in app.session_state["aogi_repo"]["note"]


def test_authorize_action_starts_oauth_when_configured(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    monkeypatch.setattr("streamlit.rerun", lambda *args, **kwargs: None)
    app = AppTest.from_string(
        _panel_script("handle_repo_action({'action': 'authorize', 'host': 'github'})\n"),
        default_timeout=30,
    )

    app.run()

    assert not app.exception
    assert str(app.session_state["aogi_oauth_url"]).startswith("https://github.com/login/oauth/authorize?")
    assert "aogi_repo_dialog" not in app.session_state


def test_oauth_action_keeps_same_composer_without_redirect_iframe(monkeypatch):
    """Toggle must not insert a zero-height iframe or remove/remount the input."""
    import json

    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    before = app.get("component_instance")[0].proto.id
    app.session_state["aogx_composer"] = {"id": "auth-1", "action": "authorize", "host": "gitlab"}
    app.run()
    assert not app.exception
    assert len(app.get("component_instance")) == 1
    component = app.get("component_instance")[0].proto
    assert component.id == before
    assert not app.get("iframe")
    args = json.loads(component.json_args)
    assert args["oauth_url"].startswith("https://gitlab.com/oauth/authorize?")
    assert args["oauth_state"] == app.session_state["aogi_oauth_state"]
    assert "sec-gitlab" not in component.json_args
    assert app.session_state["aogi_oauth_verifier"] not in component.json_args
    assert not app.session_state["aogi_messages"]


def test_popup_callback_new_session_is_relayed_not_exchanged(monkeypatch):
    import json

    monkeypatch.setattr("aogx_build.oauth.exchange_code", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Must relay")))
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30)
    app.query_params.update({"code": "fake-code", "state": "original-state"})
    app.run()
    assert not app.exception
    args = json.loads(app.get("component_instance")[0].proto.json_args)
    assert args["oauth_callback"] == {"code": "fake-code", "state": "original-state"}
    assert not app.session_state["aogi_repo"]["token"]


def test_popup_callback_action_completes_in_original_session(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    exchanges = []
    monkeypatch.setattr("aogx_build.oauth.exchange_code", lambda *a, **k: exchanges.append(k) or "oauth-token")
    monkeypatch.setattr(repos, "verify", lambda *a, **k: {"login": "ampera"})
    monkeypatch.setattr(repos, "list_repositories", lambda *a, **k: [])
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogx_composer"] = {"id": "start-1", "action": "authorize", "host": "gitlab"}
    app.run()
    state = app.session_state["aogi_oauth_state"]
    verifier = app.session_state["aogi_oauth_verifier"]
    app.session_state["aogx_composer"] = {"id": "cb-1", "action": "oauth_callback", "params": {"code": "fake-code", "state": state}}
    app.run()
    assert not app.exception
    assert app.session_state["aogi_repo"]["login"] == "ampera"
    assert exchanges[0]["code_verifier"] == verifier
    assert "aogi_oauth_state" not in app.session_state
    assert len(app.get("component_instance")) == 1
    app.run()  # Duplicate component value must not re-exchange a one-use code.
    assert len(exchanges) == 1


def test_cancel_oauth_clears_attempt_and_keeps_composer(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    app.session_state["aogx_composer"] = {"id": "start", "action": "authorize", "host": "github"}
    app.run()
    app.session_state["aogx_composer"] = {"id": "cancel", "action": "cancel_oauth"}
    app.run()
    assert not app.exception
    assert "aogi_oauth_state" not in app.session_state
    assert "dibatalkan" in app.session_state["aogi_repo"]["note"]
    assert len(app.get("component_instance")) == 1


def test_foreign_error_cannot_cancel_legitimate_attempt(monkeypatch):
    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    app = AppTest.from_string(_oauth_script(
        "st.session_state['ok'] = complete_oauth({'error': 'access_denied', 'state': 'foreign'})\n"
    )).run()
    app.session_state["aogi_oauth_state"] = "legitimate"
    app.run()
    assert not app.session_state["ok"]
    assert app.session_state["aogi_oauth_state"] == "legitimate"


def test_clear_repo_selection_preserves_connected_account(monkeypatch):
    monkeypatch.setattr("streamlit.rerun", lambda *a, **k: None)
    app = AppTest.from_string(_panel_script("handle_repo_action({'action': 'clear_repo'})\n"))
    app.session_state["aogi_repo"] = {**CONNECTED_STATE, "repo": "ampera/kasir", "base_branch": "main", "new_branch": "aogi/test"}
    app.run()
    assert not app.exception
    state = app.session_state["aogi_repo"]
    assert state["token"] == CONNECTED_STATE["token"]
    assert state["login"] == "ampera" and state["repos"] == CONNECTED_STATE["repos"]
    assert state["repo"] == state["base_branch"] == state["new_branch"] == ""


def test_refresh_repositories_preserves_selection_and_account(monkeypatch):
    monkeypatch.setattr("streamlit.rerun", lambda *a, **k: None)
    calls = []
    def listed(host, token, *, base_url=None):
        calls.append((host, token, base_url))
        return [{"value": "ampera/new-repo", "default_branch": "main"}]
    monkeypatch.setattr(repos, "list_repositories", listed)
    app = AppTest.from_string(_panel_script("handle_repo_action({'action': 'refresh_repos'})\n"))
    app.session_state["aogi_repo"] = {**CONNECTED_STATE, "repo": "ampera/kasir", "base_branch": "dev"}
    app.run()
    assert not app.exception
    state = app.session_state["aogi_repo"]
    assert state["repos"][0]["value"] == "ampera/new-repo"
    assert state["repo"] == "ampera/kasir" and state["base_branch"] == "dev"
    assert calls == [("github", CONNECTED_STATE["token"], repos.GITHUB_API)]
    assert state["token"] == CONNECTED_STATE["token"]


def test_refresh_repositories_failure_keeps_last_list(monkeypatch):
    monkeypatch.setattr("streamlit.rerun", lambda *a, **k: None)
    def failed(*a, **k):
        raise repos.RepoError("API tidak tersedia")
    monkeypatch.setattr(repos, "list_repositories", failed)
    app = AppTest.from_string(_panel_script("handle_repo_action({'action': 'refresh_repos'})\n"))
    app.session_state["aogi_repo"] = dict(CONNECTED_STATE)
    app.run()
    assert not app.exception
    assert app.session_state["aogi_repo"]["repos"] == CONNECTED_STATE["repos"]
    assert app.session_state["aogi_repo"]["token"] == CONNECTED_STATE["token"]
    assert "Gagal memperbarui" in app.session_state["aogi_repo"]["note"]


def test_gitlab_oauth_callback_uses_real_bearer_api_transport(monkeypatch):
    """Exercise exchange -> verify -> list over HTTP, without mocking helpers."""
    import json
    from urllib.parse import parse_qs
    from aogx_build import oauth

    monkeypatch.setattr("aogx_build.repo_panel._secrets", lambda: OAUTH_SECRETS)
    calls = []
    class Response:
        status = 200
        def __init__(self, payload):
            self.payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self):
            return json.dumps(self.payload).encode()
    def provider(request, timeout=None):
        calls.append(request.full_url)
        if request.full_url.endswith("/oauth/token"):
            form = parse_qs(request.data.decode())
            assert form["code_verifier"] == ["test-verifier"]
            assert form["client_secret"] == [OAUTH_SECRETS["GITLAB_CLIENT_SECRET"]]
            return Response({"access_token": "oauth-gitlab-token", "token_type": "Bearer"})
        assert request.get_header("Authorization") == "Bearer oauth-gitlab-token"
        assert request.get_header("Private-token") is None
        if request.full_url.endswith("/api/v4/user"):
            return Response({"username": "ampera"})
        assert "/api/v4/projects?" in request.full_url
        return Response([{"path_with_namespace": "ampera/app", "default_branch": "main"}])
    monkeypatch.setattr(oauth.urllib.request, "urlopen", provider)
    app = AppTest.from_string(_oauth_script("st.session_state['ok'] = complete_oauth({'code': 'test-code', 'state': 'original-state'})\n"))
    app.session_state["aogi_oauth_state"] = "original-state"
    app.session_state["aogi_oauth_verifier"] = "test-verifier"
    app.session_state["aogi_oauth_host"] = "gitlab"
    app.run()
    assert not app.exception
    assert app.session_state["ok"] is True
    assert app.session_state["aogi_repo"]["login"] == "ampera"
    assert app.session_state["aogi_repo"]["repos"][0]["value"] == "ampera/app"
    assert len(calls) == 3
