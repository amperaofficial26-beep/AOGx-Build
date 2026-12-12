"""OAuth 2.0 authorization-code flow untuk GitHub/GitLab (tanpa token manual).

Aplikasi bertindak sebagai OAuth client: pengguna diarahkan ke halaman
otorisasi provider, lalu kembali ke aplikasi dengan ``?code=...&state=...``.
Penukaran code menjadi access token dilakukan di server memakai
``client_secret`` dari Streamlit secrets, jadi pengguna tidak pernah melihat
atau menempel token.

Semua konfigurasi dibaca dari secrets:
``GITHUB_CLIENT_ID`` / ``GITHUB_CLIENT_SECRET`` dan
``GITLAB_CLIENT_ID`` / ``GITLAB_CLIENT_SECRET`` (+ ``GITLAB_URL`` untuk
self-hosted). ``AOGI_APP_URL`` opsional untuk memaksa redirect URI.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Any

from .repos import GITLAB_API  # noqa: F401  (dokumentasi nilai default)

GITHUB_AUTHORIZE = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN = "https://github.com/login/oauth/access_token"
GITHUB_API = "https://api.github.com"
SCOPES = {"github": "repo read:user", "gitlab": "api read_user"}
CLIENT_ID_KEYS = {
    "github": ("GITHUB_CLIENT_ID", "GITHUB_OAUTH_CLIENT_ID", "github.client_id"),
    "gitlab": ("GITLAB_CLIENT_ID", "GITLAB_OAUTH_CLIENT_ID", "gitlab.client_id"),
}
CLIENT_SECRET_KEYS = {
    "github": ("GITHUB_CLIENT_SECRET", "GITHUB_OAUTH_CLIENT_SECRET", "github.client_secret"),
    "gitlab": ("GITLAB_CLIENT_SECRET", "GITLAB_OAUTH_CLIENT_SECRET", "gitlab.client_secret"),
}
APP_URL_KEYS = ("AOGI_APP_URL", "APP_URL", "app.url")
TIMEOUT_SECONDS = 20


class OAuthError(RuntimeError):
    """Kesalahan otorisasi yang aman ditampilkan ke pengguna."""


def _lookup(secrets_source: Mapping[str, Any] | None, keys: tuple[str, ...]) -> str:
    if not isinstance(secrets_source, Mapping):
        return ""
    for key in keys:
        if "." in key:
            section, field = key.split(".", 1)
            nested = secrets_source.get(section)
            if isinstance(nested, Mapping) and nested.get(field):
                return str(nested[field]).strip()
            continue
        if secrets_source.get(key):
            return str(secrets_source[key]).strip()
    return ""


def client_config(host: str, secrets_source: Mapping[str, Any] | None) -> dict[str, Any]:
    """Konfigurasi OAuth untuk satu host; ``configured`` False bila belum diisi."""
    base_url = ""
    if host == "gitlab":
        base_url = _lookup(secrets_source, ("GITLAB_URL", "GITLAB_BASE_URL", "gitlab.url")) or "https://gitlab.com"
    client_id = _lookup(secrets_source, CLIENT_ID_KEYS.get(host, ()))
    client_secret = _lookup(secrets_source, CLIENT_SECRET_KEYS.get(host, ()))
    return {
        "host": host,
        "client_id": client_id,
        "client_secret": client_secret,
        "base_url": base_url.rstrip("/"),
        "scope": SCOPES.get(host, ""),
        "configured": bool(client_id and client_secret),
    }


def app_url(secrets_source: Mapping[str, Any] | None = None, headers: Mapping[str, str] | None = None) -> str:
    """URL publik aplikasi untuk redirect URI.

    Urutan: ``AOGI_APP_URL`` → header ``X-Forwarded-Proto``/``Host`` (Streamlit
    Cloud & reverse proxy) → kosong (OAuth dinonaktifkan).
    """
    forced = _lookup(secrets_source, APP_URL_KEYS) or os.environ.get("AOGI_APP_URL", "")
    if forced:
        return forced.rstrip("/")
    if not isinstance(headers, Mapping):
        return ""
    host = str(headers.get("Host") or headers.get("host") or "").strip()
    if not host:
        return ""
    proto = str(headers.get("X-Forwarded-Proto") or headers.get("x-forwarded-proto") or "https").split(",")[0].strip()
    if not proto:
        proto = "https"
    return f"{proto}://{host}".rstrip("/")


def redirect_uri(secrets_source: Mapping[str, Any] | None = None, headers: Mapping[str, str] | None = None) -> str:
    base = app_url(secrets_source, headers)
    return f"{base}/" if base else ""


def pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge) untuk PKCE S256."""
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    return verifier, challenge


def new_state() -> str:
    return secrets.token_urlsafe(24)


def authorization_url(
    host: str,
    *,
    client_id: str,
    redirect: str,
    state: str,
    code_challenge: str | None = None,
    base_url: str = "",
    scope: str | None = None,
) -> str:
    if not client_id:
        raise OAuthError("Client ID OAuth belum diisi di secrets.")
    if not redirect:
        raise OAuthError("URL aplikasi tidak dapat dideteksi; isi AOGI_APP_URL di secrets.")
    if host == "github":
        endpoint = GITHUB_AUTHORIZE
    elif host == "gitlab":
        endpoint = f"{str(base_url or 'https://gitlab.com').rstrip('/')}/oauth/authorize"
    else:
        raise OAuthError(f"Host '{host}' belum mendukung OAuth.")
    params = {
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": scope or SCOPES.get(host, ""),
        "state": state,
    }
    if code_challenge:
        params["code_challenge"] = code_challenge
        params["code_challenge_method"] = "S256"
    return f"{endpoint}?{urllib.parse.urlencode(params)}"


def _post_form(url: str, form: Mapping[str, str]) -> dict[str, Any]:
    body = urllib.parse.urlencode(form).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "AOGI.Build",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - endpoint tetap
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001
            detail = ""
        raise OAuthError(f"Provider menolak penukaran kode otorisasi (HTTP {exc.code}). {detail[:160]}".strip()) from exc
    except urllib.error.URLError as exc:
        raise OAuthError(f"Tidak bisa menghubungi server OAuth: {exc.reason}.") from exc
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError as exc:
        raise OAuthError("Balasan OAuth bukan JSON. Periksa konfigurasi OAuth app.") from exc


def exchange_code(
    host: str,
    *,
    client_id: str,
    client_secret: str,
    code: str,
    redirect: str,
    code_verifier: str | None = None,
    base_url: str = "",
) -> str:
    """Tukar authorization code menjadi access token."""
    if not (client_id and client_secret):
        raise OAuthError("Client ID/secret OAuth belum diisi di secrets.")
    if not code:
        raise OAuthError("Kode otorisasi kosong; ulangi proses tautkan akun.")
    if host == "github":
        endpoint = GITHUB_TOKEN
    elif host == "gitlab":
        endpoint = f"{str(base_url or 'https://gitlab.com').rstrip('/')}/oauth/token"
    else:
        raise OAuthError(f"Host '{host}' belum mendukung OAuth.")
    form = {
        "client_id": client_id,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect,
    }
    if code_verifier:
        form["code_verifier"] = code_verifier
    payload = _post_form(endpoint, form)
    token = str(payload.get("access_token") or "").strip()
    if not token:
        error = str(payload.get("error_description") or payload.get("error") or "").strip()
        raise OAuthError(error or "Provider tidak mengembalikan access token.")
    return token


def parse_callback(params: Mapping[str, Any] | None) -> dict[str, str]:
    """Ambil code/state/error dari query params (aman untuk QueryParams Streamlit)."""
    if not isinstance(params, Mapping):
        return {}
    result: dict[str, str] = {}
    for key in ("code", "state", "error", "error_description"):
        value = params.get(key)
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ""
        if value not in (None, ""):
            result[key] = str(value)
    return result
