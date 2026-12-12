from __future__ import annotations

import base64
import hashlib
import io
import urllib.error
import urllib.parse

import pytest

from aogx_build import oauth


def _query(url: str) -> dict[str, str]:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


def test_client_config_reads_flat_and_nested_secrets():
    flat = oauth.client_config("github", {"GITHUB_CLIENT_ID": "cid", "GITHUB_CLIENT_SECRET": "sec"})
    assert flat["configured"] is True
    assert flat["client_id"] == "cid" and flat["client_secret"] == "sec"
    assert flat["scope"] == "repo read:user"

    nested = oauth.client_config("gitlab", {"gitlab": {"client_id": "gid", "client_secret": "gsec"}, "GITLAB_URL": "https://git.contoh.id/"})
    assert nested["configured"] is True
    assert nested["base_url"] == "https://git.contoh.id"


def test_client_config_without_secrets_is_not_configured():
    config = oauth.client_config("github", {})
    assert config["configured"] is False
    assert config["client_id"] == ""


def test_app_url_uses_header_host_and_forwarded_proto():
    assert oauth.app_url({}, {"Host": "aogx-build.streamlit.app", "X-Forwarded-Proto": "https"}) == "https://aogx-build.streamlit.app"
    assert oauth.app_url({}, {"host": "localhost:8501"}) == "https://localhost:8501"
    assert oauth.app_url({}, {}) == ""


def test_app_url_can_be_forced_from_secrets(monkeypatch):
    monkeypatch.delenv("AOGI_APP_URL", raising=False)
    assert oauth.app_url({"AOGI_APP_URL": "https://contoh.id/"}, {"Host": "abaikan"}) == "https://contoh.id"


def test_redirect_uri_has_trailing_slash():
    assert oauth.redirect_uri({}, {"Host": "app.contoh.id"}) == "https://app.contoh.id/"
    assert oauth.redirect_uri({}, {}) == ""


def test_pkce_pair_matches_s256():
    verifier, challenge = oauth.pkce_pair()
    assert 43 <= len(verifier) <= 96
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")
    assert challenge == expected
    assert "=" not in challenge


def test_authorization_url_for_github_contains_pkce_and_state():
    url = oauth.authorization_url(
        "github",
        client_id="cid",
        redirect="https://app.contoh.id/",
        state="st123",
        code_challenge="chal",
    )
    assert url.startswith(oauth.GITHUB_AUTHORIZE)
    query = _query(url)
    assert query["client_id"] == "cid"
    assert query["redirect_uri"] == "https://app.contoh.id/"
    assert query["state"] == "st123"
    assert query["scope"] == "repo read:user"
    assert query["code_challenge"] == "chal"
    assert query["code_challenge_method"] == "S256"
    assert query["response_type"] == "code"


def test_authorization_url_for_self_hosted_gitlab():
    url = oauth.authorization_url(
        "gitlab",
        client_id="gid",
        redirect="https://app.contoh.id/",
        state="st",
        base_url="https://git.contoh.id",
    )
    assert url.startswith("https://git.contoh.id/oauth/authorize?")
    assert _query(url)["scope"] == "api read_user"


def test_authorization_url_requires_client_id_and_redirect():
    with pytest.raises(oauth.OAuthError, match="Client ID"):
        oauth.authorization_url("github", client_id="", redirect="https://a/", state="s")
    with pytest.raises(oauth.OAuthError, match="URL aplikasi"):
        oauth.authorization_url("github", client_id="cid", redirect="", state="s")
    with pytest.raises(oauth.OAuthError, match="belum mendukung"):
        oauth.authorization_url("bitbucket", client_id="cid", redirect="https://a/", state="s")


def test_exchange_code_returns_token(monkeypatch):
    seen: dict[str, object] = {}

    def fake_post(url, form):
        seen["url"] = url
        seen["form"] = dict(form)
        return {"access_token": "gho_token123", "token_type": "bearer"}

    monkeypatch.setattr(oauth, "_post_form", fake_post)

    token = oauth.exchange_code(
        "github",
        client_id="cid",
        client_secret="sec",
        code="kode-1",
        redirect="https://app.contoh.id/",
        code_verifier="verifier",
    )

    assert token == "gho_token123"
    assert seen["url"] == oauth.GITHUB_TOKEN
    form = seen["form"]
    assert form["grant_type"] == "authorization_code"
    assert form["redirect_uri"] == "https://app.contoh.id/"
    assert form["code_verifier"] == "verifier"


def test_exchange_code_uses_gitlab_token_endpoint(monkeypatch):
    seen: dict[str, str] = {}

    def fake_post(url, form):
        seen["url"] = url
        return {"access_token": "gltok"}

    monkeypatch.setattr(oauth, "_post_form", fake_post)

    assert oauth.exchange_code("gitlab", client_id="gid", client_secret="gsec", code="c", redirect="https://a/", base_url="https://git.contoh.id") == "gltok"
    assert seen["url"] == "https://git.contoh.id/oauth/token"


def test_exchange_code_reports_provider_error(monkeypatch):
    monkeypatch.setattr(oauth, "_post_form", lambda url, form: {"error": "bad_verification_code", "error_description": "The code passed is incorrect or expired."})

    with pytest.raises(oauth.OAuthError, match="incorrect or expired"):
        oauth.exchange_code("github", client_id="cid", client_secret="sec", code="c", redirect="https://a/")


def test_exchange_code_without_credentials_fails_clearly():
    with pytest.raises(oauth.OAuthError, match="Client ID/secret"):
        oauth.exchange_code("github", client_id="", client_secret="", code="c", redirect="https://a/")
    with pytest.raises(oauth.OAuthError, match="Kode otorisasi"):
        oauth.exchange_code("github", client_id="cid", client_secret="sec", code="", redirect="https://a/")


def test_post_form_turns_http_error_into_readable_message(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"error":"invalid_grant"}'))

    monkeypatch.setattr(oauth.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(oauth.OAuthError) as excinfo:
        oauth._post_form(oauth.GITHUB_TOKEN, {"code": "x"})

    assert "HTTP 400" in str(excinfo.value)


def test_post_form_rejects_non_json(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"<html>error</html>"

    monkeypatch.setattr(oauth.urllib.request, "urlopen", lambda request, timeout=None: Response())

    with pytest.raises(oauth.OAuthError, match="bukan JSON"):
        oauth._post_form(oauth.GITHUB_TOKEN, {"code": "x"})


def test_parse_callback_handles_streamlit_query_params():
    assert oauth.parse_callback({"code": "abc", "state": "s1"}) == {"code": "abc", "state": "s1"}
    assert oauth.parse_callback({"code": ["abc"], "state": ("s1",)}) == {"code": "abc", "state": "s1"}
    assert oauth.parse_callback({"error": "access_denied", "error_description": "User denied"}) == {
        "error": "access_denied",
        "error_description": "User denied",
    }
    assert oauth.parse_callback({}) == {}
    assert oauth.parse_callback(None) == {}
