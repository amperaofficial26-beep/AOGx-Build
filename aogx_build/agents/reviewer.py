from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from ..db import db
from ..providers.base import BudgetExceeded, NoProviderConfigured, ProviderError
from ..utils import extract_json_lenient, json_dumps, new_id, now_iso
from .base import AgentContext, BaseAgent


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
                        {"role": "system", "content": "You are an independent code reviewer. Return ONLY valid JSON with key findings, a list of objects containing severity (critical/high/medium/low), file, line, title, description, and recommendation. Review security, correctness, dependencies, and specification coverage. Do not claim tests were run."},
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
                    findings.append(
                        {
                            "severity": str(item.get("severity") or "medium").lower(),
                            "file": item.get("file"),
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
        allowed_severities = {"critical", "high", "medium", "low"}
        saved: list[dict[str, Any]] = []
        for finding in findings:
            severity = finding["severity"] if finding["severity"] in allowed_severities else "medium"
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
        context.event("review_completed", f"Review selesai: {len(saved)} temuan, {len(blocking)} bersifat blocking.", level="warning" if blocking else "info", data={"findings": len(saved), "blocking": len(blocking)})
        return {"status": "failed" if blocking else "passed", "findings": saved, "blocking": len(blocking), "ai_status": ai_status}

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
                (r"\beval\s*\(|\bexec\s*\(", "high", "Eksekusi kode dinamis", "Hindari eval/exec pada input pengguna."),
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
            if path.suffix == ".py":
                try:
                    ast.parse(content, filename=relative)
                except SyntaxError as exc:
                    findings.append({"severity": "critical", "file": relative, "line": exc.lineno, "title": "Python syntax error", "description": exc.msg, "recommendation": "Perbaiki syntax lalu jalankan regression test.", "source": "ast"})
        return findings

    @staticmethod
    def _source_files(root: Path) -> list[Path]:
        extensions = {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".json", ".md", ".txt", ".yml", ".yaml"}
        return [
            path
            for path in root.rglob("*")
            if path.is_file()
            and path.suffix in extensions
            and not any(part in {".git", "node_modules", ".venv", ".aogi_deps", "__pycache__", ".next", "dist"} for part in path.parts)
        ]

    @staticmethod
    def _file_digest(root: Path) -> list[dict[str, Any]]:
        digest = []
        for path in CodeReviewerAgent._source_files(root):
            if path.stat().st_size > 100000:
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            digest.append({"path": str(path.relative_to(root)), "content": content[:30000]})
        return digest[:120]
