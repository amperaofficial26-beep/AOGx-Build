from __future__ import annotations

from datetime import UTC, datetime

import pytest

from aogx_build import repos


def test_token_from_secrets_reads_flat_and_nested_keys():
    assert repos.token_from_secrets("github", {"GITHUB_TOKEN": " ghp_secret "}) == "ghp_secret"
    assert repos.token_from_secrets("github", {"github": {"token": "ghp_nested"}}) == "ghp_nested"
    assert repos.token_from_secrets("gitlab", {"GITLAB_PAT": "glpat-1"}) == "glpat-1"
    assert repos.token_from_secrets("github", {}) == ""
    assert repos.token_from_secrets("github", None) == ""


def test_gitlab_base_url_from_secrets():
    assert repos.gitlab_base_url({"GITLAB_URL": "https://git.contoh.id/"}) == "https://git.contoh.id"
    assert repos.gitlab_base_url({}) == "https://gitlab.com"


def test_mask_token_never_reveals_full_value():
    assert repos.mask_token("ghp_abcdefgh1234") == "••••1234"
    assert repos.mask_token("") == "••••"
    assert "abcdefgh" not in repos.mask_token("ghp_abcdefgh1234")


def test_branch_name_is_stable_and_repo_safe():
    moment = datetime(2026, 12, 10, 14, 45, tzinfo=UTC)
    assert repos.branch_name("Buatkan aplikasi kalkulator!", now=moment) == "aogi/buatkan-aplikasi-kalkulator-1210-1445"
    assert repos.branch_name("", now=moment) == "aogi/build-1210-1445"
    assert " " not in repos.branch_name("aplikasi kasir", now=moment)


def test_verify_returns_account_for_github(monkeypatch):
    calls: list[tuple[str, str]] = []

    def fake_request(method, url, *, host, token, payload=None):
        calls.append((method, url))
        assert token == "ghp_1"
        return 200, {"login": "ampera"}

    monkeypatch.setattr(repos, "_request", fake_request)

    account = repos.verify("github", "ghp_1")

    assert account == {"login": "ampera", "base_url": repos.GITHUB_API}
    assert calls == [("GET", f"{repos.GITHUB_API}/user")]


def test_verify_supports_self_hosted_gitlab(monkeypatch):
    seen: list[str] = []

    def fake_request(method, url, *, host, token, payload=None):
        seen.append(url)
        return 200, {"username": "budi"}

    monkeypatch.setattr(repos, "_request", fake_request)

    account = repos.verify("gitlab", "glpat-1", base_url="https://git.contoh.id")

    assert account["login"] == "budi"
    assert account["base_url"] == "https://git.contoh.id"
    assert seen == ["https://git.contoh.id/api/v4/user"]


def test_verify_rejects_empty_token():
    with pytest.raises(repos.RepoError, match="Token masih kosong"):
        repos.verify("github", "   ")


def test_list_repositories_skips_items_without_name(monkeypatch):
    def fake_request(method, url, *, host, token, payload=None):
        assert "user/repos" in url
        return 200, [
            {"full_name": "ampera/kasir", "default_branch": "main", "private": True},
            {"full_name": None},
        ]

    monkeypatch.setattr(repos, "_request", fake_request)

    result = repos.list_repositories("github", "ghp_1")

    assert result == [{"value": "ampera/kasir", "default_branch": "main", "private": "ya"}]


def test_list_branches_for_github_uses_repo_path(monkeypatch):
    seen: list[str] = []

    def fake_request(method, url, *, host, token, payload=None):
        seen.append(url)
        return 200, [{"name": "main"}, {"name": "dev"}]

    monkeypatch.setattr(repos, "_request", fake_request)

    assert repos.list_branches("github", "ghp_1", "ampera/kasir") == ["main", "dev"]
    assert seen[0] == f"{repos.GITHUB_API}/repos/ampera/kasir/branches?per_page=100"


def test_list_branches_for_gitlab_resolves_project_id(monkeypatch):
    seen: list[str] = []

    def fake_request(method, url, *, host, token, payload=None):
        seen.append(url)
        if "/projects/" in url and "/repository/branches" not in url:
            return 200, {"id": 42}
        return 200, [{"name": "main"}]

    monkeypatch.setattr(repos, "_request", fake_request)

    assert repos.list_branches("gitlab", "glpat-1", "grup/kasir", base_url="https://gitlab.com") == ["main"]
    assert seen[0] == f"{repos.GITLAB_API}/projects/grup%2Fkasir"
    assert seen[1] == f"{repos.GITLAB_API}/projects/42/repository/branches?per_page=100"


def test_create_branch_github_copies_sha_from_source(monkeypatch):
    calls: list[tuple[str, str, dict | None]] = []

    def fake_request(method, url, *, host, token, payload=None):
        calls.append((method, url, payload))
        if method == "GET":
            return 200, {"object": {"sha": "abc123"}}
        return 201, {"ref": "refs/heads/aogi/kalkulator-1210-1445"}

    monkeypatch.setattr(repos, "_request", fake_request)

    created = repos.create_branch("github", "ghp_1", "ampera/kasir", "aogi/kalkulator-1210-1445", source="main")

    assert created["branch"] == "aogi/kalkulator-1210-1445"
    assert calls[0] == ("GET", f"{repos.GITHUB_API}/repos/ampera/kasir/git/ref/heads/main", None)
    assert calls[1][0] == "POST"
    assert calls[1][2] == {"ref": "refs/heads/aogi/kalkulator-1210-1445", "sha": "abc123"}


def test_create_branch_gitlab_posts_branch_and_ref(monkeypatch):
    seen: list[str] = []

    def fake_request(method, url, *, host, token, payload=None):
        seen.append(f"{method} {url}")
        if method == "GET":
            return 200, {"id": 7}
        return 201, {"name": "aogi/kasir"}

    monkeypatch.setattr(repos, "_request", fake_request)

    repos.create_branch("gitlab", "glpat-1", "grup/kasir", "aogi/kasir", source="dev", base_url="https://gitlab.com")

    assert seen[-1] == (
        f"POST {repos.GITLAB_API}/projects/7/repository/branches?branch=aogi%2Fkasir&ref=dev"
    )


def test_create_branch_requires_owner_slash_repo():
    with pytest.raises(repos.RepoError, match="owner/nama-repo"):
        repos.create_branch("github", "ghp_1", "tanpa-slash", "aogi/x", source="main")


def test_http_error_message_is_helpful_and_never_leaks_token(monkeypatch):
    import urllib.error
    import io

    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"bad credentials"))

    monkeypatch.setattr(repos.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(repos.RepoError) as excinfo:
        repos.verify("github", "ghp_rahasia1234")

    message = str(excinfo.value)
    assert "Hubungkan ulang" in message and "401" in message
    assert "ghp_rahasia1234" not in message


def test_rate_limit_message_wins_over_generic_forbidden():
    message = repos._http_message("github", 403, "API rate limit exceeded")
    assert "Kuota" in message


@pytest.mark.parametrize("token", ["oauth-access-token", "glpat-manual-token"])
def test_gitlab_api_accepts_oauth_and_manual_tokens_via_bearer(monkeypatch, token):
    """GitLab OAuth tokens are not PRIVATE-TOKEN credentials."""
    import io
    import urllib.error

    seen = []
    class Response:
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self):
            return b'{"username":"ampera"}'
    def server(request, timeout=None):
        seen.append(request)
        if request.get_header("Authorization") != f"Bearer {token}":
            raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b'{"message":"401 Unauthorized"}'))
        assert request.get_header("Private-token") is None
        assert token not in request.full_url
        return Response()
    monkeypatch.setattr(repos.urllib.request, "urlopen", server)
    assert repos.verify("gitlab", token)["login"] == "ampera"
    assert len(seen) == 1


def test_gitlab_bearer_auth_used_for_projects_and_branch_writes(monkeypatch):
    import json
    seen = []
    class Response:
        status = 200
        def __init__(self, data):
            self.data = data
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def read(self):
            return json.dumps(self.data).encode()
    def server(request, timeout=None):
        assert request.get_header("Authorization") == "Bearer oauth-token"
        assert request.get_header("Private-token") is None
        seen.append((request.method, request.full_url))
        if "/projects?" in request.full_url:
            return Response([{"path_with_namespace": "team/app", "default_branch": "main"}])
        if "/repository/branches" in request.full_url:
            return Response({"name":"aogi/test"} if request.method == "POST" else [{"name":"main"}])
        return Response({"id":42})
    monkeypatch.setattr(repos.urllib.request, "urlopen", server)
    assert repos.list_repositories("gitlab", "oauth-token")[0]["value"] == "team/app"
    assert repos.list_branches("gitlab", "oauth-token", "team/app") == ["main"]
    assert repos.create_branch("gitlab", "oauth-token", "team/app", "aogi/test", source="main")["branch"] == "aogi/test"
    assert len(seen) == 5


def test_gitlab_http_auth_errors_do_not_suggest_wrong_repository_scopes():
    unauthorized = repos._http_message("gitlab", 401, "")
    forbidden = repos._http_message("gitlab", 403, "")
    assert "401" in unauthorized and "Hubungkan ulang" in unauthorized
    assert "403" in forbidden and "api" in forbidden
    assert "read_repository" not in unauthorized + forbidden
    assert "write_repository" not in unauthorized + forbidden
