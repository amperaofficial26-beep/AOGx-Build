from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from ..db import db
from ..providers.base import BudgetExceeded, NoProviderConfigured, ProviderError
from ..skills import skill_prompt_section
from ..utils import CODE_SUFFIXES, IGNORED_DIRS, extract_json_lenient, is_code_path, json_dumps, new_id, now_iso
from .base import AgentContext, BaseAgent

# Folder yang tidak pernah dipindai: hasil build, dependensi, cache, dan dokumen.
SCAN_EXCLUDED_DIRS = IGNORED_DIRS | {"build", "coverage", "out", "docs", "doc", "documentation"}
SEVERITIES = {"critical", "high", "medium", "low", "info"}
JS_SUFFIXES = {".js", ".jsx", ".ts", ".tsx"}
JS_CALL_PATTERN = re.compile(r"(?<![A-Za-z0-9_$])eval\s*\(|new\s+Function\s*\(")
SCRIPT_BLOCK = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.IGNORECASE | re.DOTALL)


def _blank(text: str) -> str:
    """Kosongkan teks tapi pertahankan newline supaya nomor baris tetap benar."""
    return "".join("\n" if char == "\n" else " " for char in text)


def strip_js_noise(source: str) -> str:
    """Buang komentar dan string JS/TS tanpa menggeser nomor baris.

    Tanpa ini, kata "eval" yang hanya disebut di dokumentasi/komentar/teks
    pesan ikut dianggap pemanggilan kode.
    """
    out: list[str] = []
    index = 0
    length = len(source)
    while index < length:
        char = source[index]
        nxt = source[index + 1] if index + 1 < length else ""
        if char == "/" and nxt == "/":
            end = source.find("\n", index)
            end = length if end == -1 else end
            out.append(_blank(source[index:end]))
            index = end
        elif char == "/" and nxt == "*":
            end = source.find("*/", index + 2)
            end = length if end == -1 else end + 2
            out.append(_blank(source[index:end]))
            index = end
        elif char in {"'", '"', "`"}:
            quote = char
            end = index + 1
            while end < length:
                if source[end] == "\\":
                    end += 2
                    continue
                if source[end] == quote:
                    end += 1
                    break
                end += 1
            out.append(_blank(source[index:end]))
            index = end
        else:
            out.append(char)
            index += 1
    return "".join(out)


def review_system_prompt() -> str:
    """System prompt Code Reviewer: review independen + skill pack profesional."""
    return (
        "You are an independent code reviewer. Return ONLY valid JSON with key findings, a list of objects containing severity (critical/high/medium/low), file, line, title, description, and recommendation. Review security, correctness, dependencies, and specification coverage. Only report problems inside application code files; documentation (.md) is not executed and must not be reported. Do not claim tests were run. Only report an issue when you can describe a concrete failure scenario step by step; do not report speculative hardening ideas, style preferences, or hypothetical misuse of trusted internal configuration (environment variables, fixed file paths) unless user-controlled data can actually reach them."
        + skill_prompt_section("code_reviewer")
    )


class CodeReviewerAgent(BaseAgent):
    role = "code_reviewer"

    def run(self, context: AgentContext) -> dict[str, Any]:
        findings = self._static_review(context)
        writer_provider = context.metadata.get("writer_provider")
        ai_status = "skipped"
        if context.providers.has_route("review"):
            try:
                response = context.providers.complete(
                    "review",
                    [
                        {"role": "system", "content": review_system_prompt()},
                        {"role": "user", "content": f"Specification:\n{json_dumps(context.specification)}\n\nFiles:\n{json_dumps(self._file_digest(context.workdir))}\n\nStatic findings:\n{json_dumps(findings)}"},
                    ],
                    project_id=context.project_id,
                    task_id=context.task_id,
                    max_tokens=5000,
                    temperature=0.1,
                    exclude_providers={writer_provider} if writer_provider else None,
                )
                payload, _ = extract_json_lenient(response.text)
                ai_findings = payload.get("findings", []) if isinstance(payload, dict) else []
                if not isinstance(ai_findings, list):
                    raise TypeError("findings must be a list")
                for item in ai_findings[:30]:
                    if not isinstance(item, dict):
                        continue
                    severity = str(item.get("severity") or "medium").lower()
                    if severity not in SEVERITIES:
                        severity = "medium"
                    file_value = item.get("file")
                    # Temuan yang menunjuk dokumen/aset tidak mungkin diperbaiki
                    # sebagai kode: turunkan ke "info" agar tidak memblokir rilis.
                    if file_value and not is_code_path(str(file_value)):
                        severity = "info"
                    findings.append(
                        {
                            "severity": severity,
                            "file": file_value,
                            "line": item.get("line"),
                            "title": str(item.get("title") or "Review finding")[:300],
                            "description": str(item.get("description") or "")[:3000],
                            "recommendation": str(item.get("recommendation") or "")[:2000],
                            "source": "ai-review",
                        }
                    )
                ai_status = f"completed:{response.provider}/{response.model}"
                context.event("independent_review_completed", f"Review independen selesai oleh {response.provider}/{response.model}.", data={"provider": response.provider, "model": response.model})
            except BudgetExceeded:
                raise
            except (ProviderError, NoProviderConfigured, ValueError, TypeError) as exc:
                ai_status = f"unavailable:{exc}"
                context.event("independent_review_skipped", f"Review AI independen tidak tersedia; pemeriksaan statis tetap dijalankan. Alasan: {exc}", level="warning")
        else:
            context.event("independent_review_skipped", "Route review belum dikonfigurasi; reviewer menjalankan pemeriksaan statis nyata.", level="warning")
        findings = self._dedupe(findings)
        saved: list[dict[str, Any]] = []
        for finding in findings:
            severity = finding["severity"] if finding["severity"] in SEVERITIES else "medium"
            # Sabuk pengaman: lokasi non-kode tidak pernah blocking.
            if finding.get("file") and not is_code_path(str(finding["file"])):
                severity = "info"
            bug_id = new_id("bug")
            db.insert(
                "bugs",
                {
                    "id": bug_id,
                    "project_id": context.project_id,
                    "task_id": context.task_id,
                    "title": finding["title"],
                    "description": finding["description"],
                    "severity": severity,
                    "status": "open",
                    "file_path": finding.get("file"),
                    "line_number": finding.get("line"),
                    "solution": finding.get("recommendation"),
                    "created_at": now_iso(),
                },
            )
            saved.append({**finding, "id": bug_id, "severity": severity})
        blocking = [item for item in saved if item["severity"] in {"critical", "high"}]
        context.event(
            "review_completed",
            f"Review selesai: {len(saved)} temuan, {len(blocking)} bersifat blocking.",
            level="warning" if blocking else "info",
            data={"findings": len(saved), "blocking": len(blocking)},
        )
        return {"status": "failed" if blocking else "passed", "findings": saved, "blocking": len(blocking), "ai_status": ai_status}

    @staticmethod
    def _dedupe(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Temuan kembar (judul + berkas + baris sama) digabung jadi satu."""
        seen: set[tuple[str, str, str]] = set()
        unique: list[dict[str, Any]] = []
        for finding in findings:
            key = (
                str(finding.get("title") or "").strip().lower(),
                str(finding.get("file") or "").strip(),
                str(finding.get("line") or "").strip(),
            )
            if key in seen:
                continue
            seen.add(key)
            unique.append(finding)
        return unique

    def _static_review(self, context: AgentContext) -> list[dict[str, Any]]:
        findings: list[dict[str, Any]] = []
        for path in self._source_files(context.workdir):
            relative = str(path.relative_to(context.workdir))
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            rules = [
                (r"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{20,}|tvly-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,})", "critical", "Kemungkinan credential tertanam", "Hapus credential dan rotasi key yang terekspos."),
                (r"shell\s*=\s*True", "high", "Shell command injection risk", "Gunakan command list tanpa shell dan validasi input."),
                (r"verify\s*=\s*False", "high", "TLS verification disabled", "Aktifkan verifikasi sertifikat TLS."),
                (r"(SELECT|INSERT|UPDATE|DELETE).*\{", "medium", "Kemungkinan SQL interpolation", "Gunakan parameterized query."),
            ]
            for pattern, severity, title, recommendation in rules:
                if "SQL" in title and path.suffix != ".py":
                    continue
                for match in re.finditer(pattern, content, flags=re.IGNORECASE):
                    line = content.count("\n", 0, match.start()) + 1
                    findings.append({"severity": severity, "file": relative, "line": line, "title": title, "description": f"Pola berisiko ditemukan pada baris {line}.", "recommendation": recommendation, "source": "static-review"})
            for line in self._dynamic_call_lines(path, content):
                findings.append(
                    {
                        "severity": "high",
                        "file": relative,
                        "line": line,
                        "title": "Eksekusi kode dinamis",
                        "description": f"Pemanggilan eval/exec nyata pada baris {line}.",
                        "recommendation": "Hindari eval/exec pada input pengguna; pakai parser atau pemetaan fungsi eksplisit.",
                        "source": "static-review",
                    }
                )
            if path.suffix == ".py":
                try:
                    ast.parse(content, filename=relative)
                except SyntaxError as exc:
                    findings.append({"severity": "critical", "file": relative, "line": exc.lineno, "title": "Python syntax error", "description": exc.msg, "recommendation": "Perbaiki syntax lalu jalankan regression test.", "source": "ast"})
        return findings

    @classmethod
    def _dynamic_call_lines(cls, path: Path, content: str) -> list[int]:
        """Baris yang benar-benar memanggil eval()/exec()/new Function()."""
        suffix = path.suffix.lower()
        if suffix == ".py":
            try:
                tree = ast.parse(content)
            except SyntaxError:
                return []  # syntax error dilaporkan terpisah oleh pemeriksaan AST
            return [
                node.lineno
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}
            ]
        if suffix in JS_SUFFIXES:
            return cls._match_lines(strip_js_noise(content))
        if suffix == ".html":
            lines: list[int] = []
            for block in SCRIPT_BLOCK.finditer(content):
                offset = content.count("\n", 0, block.start(1))
                for line in cls._match_lines(strip_js_noise(block.group(1))):
                    lines.append(line + offset)
            return lines
        return []

    @staticmethod
    def _match_lines(source: str) -> list[int]:
        return [source.count("\n", 0, match.start()) + 1 for match in JS_CALL_PATTERN.finditer(source)]

    @staticmethod
    def _source_files(root: Path) -> list[Path]:
        """Berkas kode aplikasi saja — dokumen, dependensi, dan hasil build dilewati."""
        files: list[Path] = []
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in CODE_SUFFIXES:
                continue
            parts = {part.lower() for part in path.relative_to(root).parts[:-1]}
            if parts & SCAN_EXCLUDED_DIRS:
                continue
            files.append(path)
        return files

    @staticmethod
    def _context_files(root: Path) -> list[Path]:
        """Berkas konteks untuk review AI (kode + dokumentasi pendukung)."""
        extensions = CODE_SUFFIXES | {".css", ".json", ".md", ".txt", ".yml", ".yaml"}
        return [
            path
            for path in root.rglob("*")
            if path.is_file()
            and path.suffix.lower() in extensions
            and not any(part in {".git", "node_modules", ".venv", ".aogi_deps", "__pycache__", ".next", "dist"} for part in path.parts)
        ]

    @staticmethod
    def _file_digest(root: Path) -> list[dict[str, Any]]:
        digest = []
        for path in CodeReviewerAgent._context_files(root):
            if path.stat().st_size > 100000:
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            digest.append({"path": str(path.relative_to(root)), "content": content[:30000]})
        return digest[:120]
