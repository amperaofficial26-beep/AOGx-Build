"""Integrasi repositori GitHub/GitLab untuk pemilihan repo + branch di composer.

Modul ini hanya berbicara dengan REST API resmi memakai token akses pengguna.
Token tidak pernah ditulis ke disk, tidak pernah dikirim ke model AI, dan tidak
pernah ditampilkan utuh di UI — hanya empat karakter terakhir untuk konfirmasi.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from .utils import slugify

GITHUB_API = "https://api.github.com"
GITLAB_API = "https://gitlab.com/api/v4"
HOST_LABELS = {"github": "GitHub", "gitlab": "GitLab"}
ACCOUNT_PATH = "/settings/connections/applications"
TOKEN_KEYS = {
    "github": ("GITHUB_TOKEN", "GITHUB_PAT", "GH_TOKEN", "github.token"),
    "gitlab": ("GITLAB_TOKEN", "GITLAB_PAT", "gitlab.token"),
}
BASE_URL_KEYS = ("GITLAB_URL", "GITLAB_BASE_URL", "gitlab.url")
TIMEOUT_SECONDS = 20


class RepoError(RuntimeError):
    """Kesalahan yang aman ditampilkan ke pengguna (tanpa membocorkan token)."""


def host_label(host: str) -> str:
    return HOST_LABELS.get(str(host), str(host))


def mask_token(token: str | None) -> str:
    value = str(token or "")
    if len(value) < 4:
        return "••••"
    return "••••" + value[-4:]


def token_from_secrets(host: str, secrets: Mapping[str, Any] | None) -> str:
    """Ambil token dari Streamlit secrets; nilai kosong berarti belum diisi."""
    if not isinstance(secrets, Mapping):
        return ""
    for key in TOKEN_KEYS.get(host, ()):
        if "." in key:
            section, field = key.split(".", 1)
            nested = secrets.get(section)
            if isinstance(nested, Mapping) and nested.get(field):
                return str(nested[field]).strip()
            continue
        if secrets.get(key):
            return str(secrets[key]).strip()
    return ""


def gitlab_base_url(secrets: Mapping[str, Any] | None = None) -> str:
    if isinstance(secrets, Mapping):
        for key in BASE_URL_KEYS:
            if "." in key:
                section, field = key.split(".", 1)
                nested = secrets.get(section)
                if isinstance(nested, Mapping) and nested.get(field):
                    return str(nested[field]).strip().rstrip("/")
                continue
            if secrets.get(key):
                return str(secrets[key]).strip().rstrip("/")
    return "https://gitlab.com"


def _api_base(host: str, base_url: str | None = None) -> str:
    if host == "github":
        return str(base_url or GITHUB_API).rstrip("/")
    base = str(base_url or "https://gitlab.com").rstrip("/")
    return base if base.endswith("/api/v4") else f"{base}/api/v4"


def _request(
    method: str,
    url: str,
    *,
    host: str,
    token: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    # GitLab OAuth access tokens require Bearer authentication. PRIVATE-TOKEN
    # is a PAT header and caused a 401 immediately after a valid code exchange.
    # GitLab PATs also accept Bearer, so both connection paths share this header.
    headers = {"Accept": "application/json", "User-Agent": "AOGI.Build", "Authorization": f"Bearer {token}"}
    if host == "github":
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - host tetap
            body = response.read().decode("utf-8", "replace")
            return response.status, json.loads(body) if body.strip() else None
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001 - pesan error tetap harus muncul
            detail = ""
        message = _http_message(host, exc.code, detail)
        raise RepoError(message) from exc
    except urllib.error.URLError as exc:
        raise RepoError(f"Tidak bisa menghubungi {host_label(host)}: {exc.reason}. Periksa koneksi internet.") from exc
    except TimeoutError as exc:
        raise RepoError(f"{host_label(host)} tidak merespons dalam {TIMEOUT_SECONDS} detik.") from exc


def _http_message(host: str, status: int, detail: str) -> str:
    label = host_label(host)
    if status == 429 or (status == 403 and "rate" in detail.lower()):
        return f"Kuota permintaan {label} habis (429). Coba lagi beberapa menit."
    if status == 401:
        return (
            f"{label} menolak autentikasi (401). Access token tidak valid, kedaluwarsa, atau dicabut. "
            "Hubungkan ulang lewat toggle otorisasi. Jika memakai token manual, periksa token tersebut."
        )
    if status == 403:
        scope = "`repo`" if host == "github" else "`api`"
        return (
            f"{label} menolak akses (403). Periksa scope {scope}, izin aplikasi, dan peran akun pada repositori. "
            "Membuat branch memerlukan akses tulis melalui REST API."
        )
    if status == 404:
        return f"{label} tidak menemukan repositori/cabang tersebut (404). Periksa nama repo dan aksesnya."
    if status == 409:
        return f"Cabang itu sudah ada di {label} (409). Pilih nama branch lain."
    return f"{label} membalas HTTP {status}. {detail[:200]}".strip()


def verify(host: str, token: str, *, base_url: str | None = None) -> dict[str, str]:
    """Cek token dan kembalikan identitas akun."""
    token = str(token or "").strip()
    if not token:
        raise RepoError("Token masih kosong. Tempel personal access token terlebih dahulu.")
    if host == "github":
        _, payload = _request("GET", f"{_api_base(host, base_url)}/user", host=host, token=token)
        login = str((payload or {}).get("login") or "")
        if not login:
            raise RepoError("GitHub tidak mengembalikan nama akun. Token mungkin tidak valid.")
        return {"login": login, "base_url": str(base_url or GITHUB_API).rstrip("/")}
    if host != "gitlab":
        raise RepoError(f"Host '{host}' belum didukung. Pilih GitHub atau GitLab.")
    base = str(base_url or "https://gitlab.com").rstrip("/")
    _, payload = _request("GET", f"{_api_base(host, base)}/user", host=host, token=token)
    login = str((payload or {}).get("username") or "")
    if not login:
        raise RepoError("GitLab tidak mengembalikan nama akun. Token mungkin tidak valid.")
    return {"login": login, "base_url": base}


def list_repositories(host: str, token: str, *, base_url: str | None = None, limit: int = 60) -> list[dict[str, str]]:
    """Daftar repositori yang bisa diakses token (terbaru lebih dulu)."""
    if host == "github":
        url = f"{_api_base(host, base_url)}/user/repos?per_page={limit}&sort=updated&affiliation=owner,collaborator,organization_member"
        _, payload = _request("GET", url, host=host, token=token)
        return [
            {
                "value": str(item.get("full_name") or ""),
                "default_branch": str(item.get("default_branch") or "main"),
                "private": "ya" if item.get("private") else "tidak",
            }
            for item in (payload or [])
            if item.get("full_name")
        ]
    if host != "gitlab":
        raise RepoError(f"Host '{host}' belum didukung.")
    url = f"{_api_base(host, base_url)}/projects?membership=true&per_page={limit}&order_by=last_activity_at&simple=true"
    _, payload = _request("GET", url, host=host, token=token)
    return [
        {
            "value": str(item.get("path_with_namespace") or ""),
            "default_branch": str(item.get("default_branch") or "main"),
            "private": "ya" if item.get("visibility") == "private" else "tidak",
        }
        for item in (payload or [])
        if item.get("path_with_namespace")
    ]


def _github_repo_path(repo: str) -> str:
    parts = str(repo or "").strip().strip("/").split("/")
    if len(parts) != 2 or not all(parts):
        raise RepoError("Nama repo GitHub harus berbentuk owner/nama-repo.")
    return f"{parts[0]}/{parts[1]}"


def _gitlab_project_id(host: str, token: str, repo: str, base_url: str | None) -> str:
    path = urllib.parse.quote(str(repo or "").strip().strip("/"), safe="")
    if not path:
        raise RepoError("Nama repo GitLab masih kosong.")
    _, payload = _request("GET", f"{_api_base(host, base_url)}/projects/{path}", host=host, token=token)
    project_id = str((payload or {}).get("id") or "")
    if not project_id:
        raise RepoError(f"Repositori '{repo}' tidak ditemukan di GitLab.")
    return project_id


def list_branches(host: str, token: str, repo: str, *, base_url: str | None = None, limit: int = 100) -> list[str]:
    if host == "github":
        url = f"{_api_base(host, base_url)}/repos/{_github_repo_path(repo)}/branches?per_page={limit}"
        _, payload = _request("GET", url, host=host, token=token)
        return [str(item.get("name")) for item in (payload or []) if item.get("name")]
    if host != "gitlab":
        raise RepoError(f"Host '{host}' belum didukung.")
    project_id = _gitlab_project_id(host, token, repo, base_url)
    url = f"{_api_base(host, base_url)}/projects/{project_id}/repository/branches?per_page={limit}"
    _, payload = _request("GET", url, host=host, token=token)
    return [str(item.get("name")) for item in (payload or []) if item.get("name")]


def create_branch(
    host: str,
    token: str,
    repo: str,
    branch: str,
    *,
    source: str,
    base_url: str | None = None,
) -> dict[str, str]:
    """Buat branch baru dari ``source`` dan kembalikan informasinya."""
    branch = str(branch or "").strip()
    if not branch:
        raise RepoError("Nama branch baru masih kosong.")
    source = str(source or "").strip() or "main"
    if host == "github":
        repo_path = _github_repo_path(repo)
        api = _api_base(host, base_url)
        _, ref = _request("GET", f"{api}/repos/{repo_path}/git/ref/heads/{urllib.parse.quote(source, safe='')}", host=host, token=token)
        sha = str(((ref or {}).get("object") or {}).get("sha") or "")
        if not sha:
            raise RepoError(f"Branch sumber '{source}' tidak ditemukan di {repo}.")
        _request(
            "POST",
            f"{api}/repos/{repo_path}/git/refs",
            host=host,
            token=token,
            payload={"ref": f"refs/heads/{branch}", "sha": sha},
        )
        return {"repo": repo, "branch": branch, "source": source}
    if host != "gitlab":
        raise RepoError(f"Host '{host}' belum didukung.")
    project_id = _gitlab_project_id(host, token, repo, base_url)
    _request(
        "POST",
        f"{_api_base(host, base_url)}/projects/{project_id}/repository/branches?branch={urllib.parse.quote(branch, safe='')}&ref={urllib.parse.quote(source, safe='')}",
        host=host,
        token=token,
    )
    return {"repo": repo, "branch": branch, "source": source}


def branch_name(idea: str, *, now: datetime | None = None) -> str:
    """Nama branch kerja AOGI, mis. ``aogi/kalkulator-1210-1445``."""
    moment = now or datetime.now(UTC)
    slug = slugify(idea or "build", fallback="build")[:40].strip("-._") or "build"
    return f"aogi/{slug}-{moment.strftime('%m%d-%H%M')}"
