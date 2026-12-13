"""Browser-test fixture only: Streamlit app + local fake OAuth provider.

Run from the repository root:
  PYTHONPATH=. .venv/bin/python -m streamlit run tests/fixtures/oauth_app.py \
      --server.address 0.0.0.0 --server.port 8502 --server.headless true \
      --server.fileWatcherType none

All credentials and account data are fake. Real exchange/API client code calls
only this local mock provider, which verifies PKCE and rejects non-Bearer API
requests. Never use this fixture as the production entry point or with real
provider credentials.
"""
from html import escape
import base64
import hashlib
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlparse

import streamlit as st

from aogx_build import repo_panel


class Provider(BaseHTTPRequestHandler):
    isolate = False
    codes = {}

    def json_response(self, payload, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    def api_authorized(self):
        # Strictly reject the old PRIVATE-TOKEN implementation. Browser tests
        # must exercise the real HTTP transport, not mocked verify/list helpers.
        if self.headers.get("Authorization") != "Bearer fake-access-token" or self.headers.get("PRIVATE-TOKEN"):
            self.json_response({"message": "401 Unauthorized"}, 401)
            return False
        return True

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/test/enable-coop":
            type(self).isolate = True
            return self.json_response({"ok": True})
        if parsed.path.startswith("/api/v4/"):
            if not self.api_authorized():
                return
            if parsed.path == "/api/v4/user":
                return self.json_response({"username": "oauth-browser-test"})
            if parsed.path == "/api/v4/projects":
                return self.json_response([{"path_with_namespace": "test/repo", "default_branch": "main"}])
            if parsed.path.endswith("/repository/branches"):
                return self.json_response([{"name": "main"}, {"name": "develop"}])
            return self.json_response({"id": 42})
        code = secrets.token_urlsafe(20)
        type(self).codes[code] = query.get("code_challenge", [""])[0]
        callback = "http://localhost:8502/?" + urlencode({
            "code": code, "state": query.get("state", [""])[0],
        })
        body = ('<!doctype html><title>Mock OAuth provider</title>'
                '<h1>Authorize test account</h1><a id="approve" href="'
                + escape(callback) + '">Authorize</a>').encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if type(self).isolate:
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/oauth/token":
            form = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode())
            get = lambda key: form.get(key, [""])[0]
            challenge = base64.urlsafe_b64encode(hashlib.sha256(get("code_verifier").encode()).digest()).decode().rstrip("=")
            valid = (get("client_id") == "fake-client" and get("client_secret") == "fake-secret"
                     and get("grant_type") == "authorization_code" and get("redirect_uri") == "http://localhost:8502/"
                     and get("code") in type(self).codes and type(self).codes[get("code")] == challenge)
            if not valid:
                return self.json_response({"error": "invalid_grant"}, 400)
            type(self).codes.pop(get("code"))
            return self.json_response({"access_token": "fake-access-token", "token_type": "Bearer"})
        if parsed.path.startswith("/api/v4/") and self.api_authorized():
            return self.json_response({"name": parse_qs(parsed.query).get("branch", [""])[0]}, 201)


@st.cache_resource
def provider():
    server = ThreadingHTTPServer(("0.0.0.0", 8503), Provider)
    Thread(target=server.serve_forever, daemon=True).start()
    return server


provider()
repo_panel._secrets = lambda: {
    "GITLAB_CLIENT_ID": "fake-client", "GITLAB_CLIENT_SECRET": "fake-secret",
    "GITLAB_URL": "http://localhost:8503", "AOGI_APP_URL": "http://localhost:8502",
}

import app  # noqa: E402 - patches must precede application execution

app.main()
