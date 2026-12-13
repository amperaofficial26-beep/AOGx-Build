"""Browser-test fixture only: Streamlit app + local fake OAuth provider.

Run from the repository root:
  PYTHONPATH=. .venv/bin/python -m streamlit run tests/fixtures/oauth_app.py \
      --server.address 0.0.0.0 --server.port 8502 --server.headless true \
      --server.fileWatcherType none

All credentials, account API calls, and code exchange here are fake. Never use
this fixture as the production entry point or with real provider credentials.
"""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlparse

import streamlit as st

from aogx_build import oauth, repo_panel, repos


class Provider(BaseHTTPRequestHandler):
    isolate = False

    def do_GET(self):
        if self.path == "/test/enable-coop":
            type(self).isolate = True
        # COOP deliberately severs window.opener like an isolating provider.

        query = parse_qs(urlparse(self.path).query)
        callback = "http://localhost:8502/?" + urlencode({
            "code": "fake-code", "state": query.get("state", [""])[0],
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


@st.cache_resource
def provider():
    server = ThreadingHTTPServer(("0.0.0.0", 8503), Provider)
    Thread(target=server.serve_forever, daemon=True).start()
    return server


def exchange(host, **kwargs):
    assert host == "gitlab" and kwargs["code"] == "fake-code"
    assert kwargs["code_verifier"]
    return "fake-access-token"


provider()
repo_panel._secrets = lambda: {
    "GITLAB_CLIENT_ID": "fake-client", "GITLAB_CLIENT_SECRET": "fake-secret",
    "GITLAB_URL": "http://localhost:8503", "AOGI_APP_URL": "http://localhost:8502",
}
oauth.exchange_code = exchange
repos.verify = lambda *a, **k: {"login": "oauth-browser-test", "base_url": "http://localhost:8503"}
repos.list_repositories = lambda *a, **k: [{"value": "test/repo", "default_branch": "main"}]

import app  # noqa: E402 - patches must precede application execution

app.main()
