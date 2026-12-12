from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

IGNORED_DIRS = {".git", "node_modules", ".venv", "venv", ".aogi_deps", "__pycache__", ".next", "dist", "data", ".cache", ".pytest_cache", ".mypy_cache", ".ruff_cache"}

# Hanya berkas kode aplikasi yang dipindai pemeriksa keamanan/analisis statis.
# Dokumen (docs/, semua *.md), aset data, dan konfigurasi tidak berisi kode yang
# bisa dieksekusi, jadi kata "eval()" di dalamnya bukan temuan.
CODE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".html"}
NON_CODE_DIRS = {"docs", "doc", "documentation"}


def is_code_path(path: str | None) -> bool:
    """True hanya untuk jalur berkas kode aplikasi (bukan dokumen/aset)."""
    if not path:
        return False
    cleaned = str(path).replace("\\", "/").strip()
    if not cleaned:
        return False
    candidate = Path(cleaned)
    if candidate.suffix.lower() not in CODE_SUFFIXES:
        return False
    parts = [part.lower() for part in candidate.parts[:-1]]
    return not any(part in NON_CODE_DIRS or part in IGNORED_DIRS for part in parts)


def copy_workspace(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(*IGNORED_DIRS))


def create_worktree(project_id: str, run_id: int, task_id: str) -> Path:
    from .config import settings

    workspace = settings.projects_dir / project_id / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    worktree = settings.runs_dir / project_id / str(run_id) / "worktrees" / task_id
    copy_workspace(workspace, worktree)
    return worktree


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id(prefix: str = "") -> str:
    from uuid import uuid4

    value = uuid4().hex
    return f"{prefix}_{value}" if prefix else value


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def json_loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def slugify(value: str, fallback: str = "project") -> str:
    value = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip().lower())
    value = re.sub(r"-+", "-", value).strip("-._")
    return value[:80] or fallback


# Kata umum pada perintah build yang tidak layak jadi nama aplikasi
# ("buatkan aplikasi kalkulator" → "Kalkulator", bukan slug perintah).
NAME_STOPWORDS = {
    "buat", "buatkan", "buatlah", "bikin", "bikinkan", "tolong", "mohon", "please",
    "saya", "aku", "kami", "kita", "my", "our",
    "aplikasi", "app", "website", "web", "situs", "halaman", "program", "software",
    "sistem", "project", "proyek", "tugas", "aplikasinya",
    "untuk", "yang", "dengan", "dan", "atau", "ini", "itu", "sebuah", "agar",
    "supaya", "bisa", "dapat", "akan", "para", "buatin", "bikinin",
    "simple", "sederhana", "minimalis", "modern", "keren", "bagus", "baik",
    "baru", "kecil", "mini", "lengkap", "full", "donk", "dong", "yah", "ya",
    "create", "make", "build", "an", "a", "the", "for", "with", "and",
    # Kata pengisi/pertanyaan: dulu ikut jadi nama (\`bisa buat aplikasi nggak\` →
    # "Nggak"). Semua ini bukan nama aplikasi.
    "kamu", "anda", "kau", "kalian", "bisakah", "dapatkah", "boleh", "bolehkah",
    "nggak", "ngga", "enggak", "gak", "ga", "tidak", "tak", "kah", "kan",
    "apakah", "apa", "mau", "ingin", "pengen", "butuh", "perlu", "minta",
    "coba", "suatu", "deh", "sih", "nih", "loh", "kok", "aja", "saja",
    "juga", "dulu", "pakai", "menggunakan", "punya", "milik", "nya", "banget",
    "kak", "min", "mas", "mbak", "halo", "hai", "hello", "hi",
}
TARGET_PREFIX_PATTERN = re.compile(
    r"^\s*/(?:web|html|streamlit(?:\+github)?|flask|fastapi|react|nextjs)\b",
    re.IGNORECASE,
)


def derive_project_name(instruction: str) -> str:
    """Nama aplikasi yang rapi dari instruksi pengguna (bukan slug perintah).

    Contoh: "buatkan saya aplikasi kalkulator" → "Kalkulator".
    Prefix target ("/react …") dibuang, dan kata pengisi/pertanyaan tidak pernah
    dipakai jadi nama — dulu "bisa buat aplikasi nggak" menghasilkan "Nggak".
    """
    text = (instruction or "").strip()
    if not text:
        return "Aplikasi Saya"
    first_line = text.split("\n", 1)[0][:160]
    first_line = TARGET_PREFIX_PATTERN.sub(" ", first_line)
    words = re.findall(r"[A-Za-z][A-Za-z0-9']*", first_line)
    core = [word for word in words if len(word) > 1 and word.lower() not in NAME_STOPWORDS]
    if not core:
        return "Aplikasi Saya"
    # Pertahankan penulisan khusus seperti "SQLite"/"API", selebihnya Title Case.
    labelled = [word if not word.islower() else word.capitalize() for word in core[:3]]
    return " ".join(labelled)[:48]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_json(text: str) -> Any:
    """Extract the first balanced JSON object/array from model output."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except ValueError:
        pass
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        raise ValueError("Model output did not contain JSON")
    start = min(starts)
    opening = text[start]
    closing = "}" if opening == "{" else "]"
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == opening:
            depth += 1
        elif char == closing:
            depth -= 1
            if depth == 0:
                return json.loads(text[start : index + 1])
    raise ValueError("Unterminated JSON in model output")


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text


def _escape_raw_control_chars(text: str) -> str:
    """Model kadang menulis newline mentah di dalam string JSON (JSON invalid)."""
    mapping = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}
    output: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            elif char in mapping:
                output.append(mapping[char])
                continue
        elif char == '"':
            in_string = True
        output.append(char)
    return "".join(output)


def _close_open_json(text: str) -> str:
    """Tutup string/kurung yang terpotong karena batas token model."""
    stack: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "{[":
            stack.append("}" if char == "{" else "]")
        elif char in "}]":
            if stack and stack[-1] == char:
                stack.pop()
    suffix = '"' if in_string else ""
    suffix += "".join(reversed(stack))
    return text + suffix


def extract_json_lenient(text: str) -> tuple[Any, bool]:
    """Parse JSON dari model dengan toleransi newline mentah dan output terpotong.

    Mengembalikan ``(payload, truncated)``; ``truncated`` menandakan hasil
    dipaksa ditutup, jadi elemen terakhir bisa saja tidak lengkap.
    """
    try:
        return extract_json(text), False
    except ValueError:
        pass
    stripped = _strip_fences(text)
    starts = [index for index in (stripped.find("{"), stripped.find("[")) if index >= 0]
    if not starts:
        raise ValueError("Model output did not contain JSON")
    candidate = stripped[min(starts) :]
    escaped = _escape_raw_control_chars(candidate)
    attempts = ((escaped, False), (_close_open_json(escaped), True))
    for variant, truncated in attempts:
        for attempt in (variant, re.sub(r",\s*([}\]])", r"\1", variant)):
            try:
                return json.loads(attempt), truncated
            except ValueError:
                continue
    raise ValueError("Model output JSON could not be repaired")


def truncate(text: str, limit: int = 4000) -> str:
    if len(text) <= limit:
        return text
    return text[: limit // 2] + "\n... [truncated] ...\n" + text[-limit // 2 :]


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    if seconds < 1:
        return f"{int(seconds * 1000)}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m {secs}s"
