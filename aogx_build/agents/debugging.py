from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..db import db
from ..providers.base import BudgetExceeded, NoProviderConfigured, ProviderError
from ..skills import skill_prompt_section
from ..utils import extract_json_lenient, is_code_path, json_dumps, now_iso
from .base import AgentContext, BaseAgent


class DebuggingAgent(BaseAgent):
    role = "debugging"

    def run(self, context: AgentContext) -> dict[str, Any]:
        rows = db.fetch_all(
            "SELECT * FROM bugs WHERE project_id = ? AND status = 'open' ORDER BY created_at DESC LIMIT 20",
            (context.project_id,),
        )
        bugs = [dict(row) for row in rows]
        if not bugs:
            context.event("debugging_skipped", "Tidak ada bug terbuka untuk dianalisis.")
            return {"status": "no_bugs", "patches": []}
        # Fokus ke temuan blocking (critical/high) supaya permintaan model kecil,
        # jawabannya tidak terpotong, dan patch benar-benar dihasilkan.
        blocking = [bug for bug in bugs if bug.get("severity") in {"critical", "high"}]
        # Temuan yang lokasinya jelas bukan berkas kode (docs/, *.md, dsb.) tidak
        # mungkin diperbaiki lewat patch: tandai false positive, jangan dipatch.
        false_positives = [bug for bug in bugs if bug.get("file_path") and not is_code_path(str(bug["file_path"]))]
        false_positive_ids = {bug["id"] for bug in false_positives}
        actionable = [bug for bug in bugs if bug["id"] not in false_positive_ids]
        for bug in false_positives:
            db.update(
                "bugs",
                {
                    "status": "false_positive",
                    "resolved_at": now_iso(),
                    "solution": (
                        f"Diabaikan sebagai false positive: {bug.get('file_path')} bukan berkas kode aplikasi "
                        "(dokumen/aset tidak dieksekusi), jadi tidak ada yang perlu diperbaiki."
                    ),
                },
                {"id": bug["id"]},
            )
        if false_positives:
            context.event(
                "debugging_false_positives",
                f"{len(false_positives)} temuan diabaikan sebagai false positive karena berada di berkas non-kode.",
                level="info",
                data={"bugs": [bug["id"] for bug in false_positives]},
            )
        blocking = [bug for bug in blocking if bug["id"] not in false_positive_ids]
        focus = blocking or [bug for bug in actionable if bug.get("severity") not in {"info"}]
        if not focus:
            diagnosis = (
                "Tidak ada temuan blocking yang nyata untuk diperbaiki: seluruh temuan terbuka "
                "berada di berkas non-kode atau bersifat saran non-blocking. Tidak ada patch yang diperlukan."
            )
            context.event("debugging_no_blocking", diagnosis, level="info", data={"bugs": [bug["id"] for bug in bugs]})
            return {"status": "no_blocking", "patches": [], "diagnosis": diagnosis, "bugs": []}
        context.event(
            "debugging_started",
            f"Debugging Agent menganalisis {len(focus)} masalah terbuka "
            f"({len(blocking)} blocking dari {len(bugs)} temuan).",
        )
        candidate_files = self._candidate_files(context, focus)
        patches: dict[str, str] = {}
        diagnosis = ""
        if context.providers.has_route("coding") and candidate_files:
            try:
                response = context.providers.complete(
                    "coding",
                    [
                        {
                            "role": "system",
                            "content": (
                                "You are a debugging engineer. Diagnose the root cause and return ONLY JSON: "
                                '{"diagnosis": "...", "patches": [{"path": "relative/path", "content": "complete corrected file"}]}. '
                                "Patch at most 4 files, most important first, and keep every file complete. "
                                "Preserve working functionality. Include or update a regression test when possible. "
                                "Escape newlines inside JSON strings. Never include secrets."
                                + skill_prompt_section("debugging")
                            ),
                        },
                        {"role": "user", "content": f"Bugs:\n{json_dumps(focus[:6])}\n\nCandidate files:\n{json_dumps(self._read_files(context.workdir, candidate_files))}\n\nSpecification:\n{json_dumps(context.specification)}"},
                    ],
                    project_id=context.project_id,
                    task_id=context.task_id,
                    max_tokens=16000,
                    temperature=0.1,
                )
                # Keluaran model sering memuat newline mentah atau terpotong di
                # tengah berkas; parse ketat membuat seluruh patch hilang dan
                # build berakhir needs_attention.
                payload, truncated = extract_json_lenient(response.text)
                if not isinstance(payload, dict):
                    raise TypeError("Debug output must be an object")
                diagnosis = str(payload.get("diagnosis") or "")[:4000]
                raw_patches = payload.get("patches")
                if not isinstance(raw_patches, list):
                    raw_patches = []
                if truncated and raw_patches:
                    raw_patches = raw_patches[:-1]
                    context.event(
                        "debug_output_truncated",
                        "Keluaran patch model terpotong; patch terakhir diabaikan agar berkas tidak tertulis separuh.",
                        level="warning",
                    )
                for patch in raw_patches:
                    if isinstance(patch, dict) and isinstance(patch.get("path"), str) and isinstance(patch.get("content"), str):
                        path = self._safe_path(context.workdir, patch["path"])
                        if path.stat().st_size > 500000 if path.exists() else False:
                            raise ValueError("Patch file too large")
                        patches[patch["path"]] = patch["content"]
                context.event("debug_patch_generated", f"Model menghasilkan {len(patches)} patch perbaikan.", data={"provider": response.provider, "model": response.model})
            except BudgetExceeded:
                raise
            except (ProviderError, NoProviderConfigured, ValueError, TypeError) as exc:
                context.event("debug_ai_unavailable", f"Patch AI tidak tersedia; beralih ke perbaikan deterministik terbatas. Alasan: {exc}", level="warning")
        if not patches:
            patches = self._deterministic_fixes(context, candidate_files)
        if not patches:
            # Jangan mengklaim sudah memperbaiki apa pun: pesan ini dulu berbunyi
            # "Applied safe deterministic fixes ..." padahal tidak ada patch,
            # sehingga log build terlihat kontradiktif dan membingungkan.
            diagnosis = diagnosis or (
                f"Tidak ada patch otomatis yang aman untuk {len(bugs)} temuan terbuka; "
                "perbaikan manual diperlukan dan detailnya tersimpan di daftar bug."
            )
            context.event("debugging_unresolved", diagnosis, level="error", data={"bug_count": len(bugs)})
            return {"status": "unresolved", "patches": [], "diagnosis": diagnosis, "bugs": [bug["id"] for bug in bugs]}
        for relative, content in patches.items():
            path = self._safe_path(context.workdir, relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        diagnosis = diagnosis or f"{len(patches)} berkas diperbaiki dengan patch deterministik yang aman."
        context.event("debugging_patched", f"{len(patches)} file diperbaiki. Menunggu regression test.", data={"files": sorted(patches), "diagnosis": diagnosis})
        return {"status": "repaired", "patches": sorted(patches), "diagnosis": diagnosis, "bugs": [bug["id"] for bug in actionable]}

    @staticmethod
    def _candidate_files(context: AgentContext, bugs: list[dict[str, Any]]) -> list[str]:
        files: list[str] = []
        for bug in bugs:
            if bug.get("file_path") and is_code_path(str(bug["file_path"])):
                files.append(bug["file_path"])
            files.extend(re.findall(r"File \"([^\"]+\.(?:py|js|jsx|ts|tsx|html|css))\"", bug.get("description") or ""))
            files.extend(re.findall(r"([A-Za-z0-9_./-]+\.(?:py|js|jsx|ts|tsx)):\d+", bug.get("description") or ""))
        return list(dict.fromkeys(files))[:8]

    @staticmethod
    def _read_files(root: Path, files: list[str]) -> dict[str, str]:
        result = {}
        for relative in files:
            try:
                path = DebuggingAgent._safe_path(root, relative)
                if path.is_file() and path.stat().st_size < 200000:
                    result[relative] = path.read_text(encoding="utf-8")
            except (ValueError, OSError, UnicodeDecodeError):
                continue
        return result

    @staticmethod
    def _safe_path(root: Path, relative: str) -> Path:
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("Patch path escapes workspace")
        return path

    @staticmethod
    def _deterministic_fixes(context: AgentContext, candidates: list[str]) -> dict[str, str]:
        patches: dict[str, str] = {}
        for relative in candidates:
            try:
                path = DebuggingAgent._safe_path(context.workdir, relative)
                if not path.is_file():
                    continue
                content = path.read_text(encoding="utf-8")
            except (ValueError, OSError, UnicodeDecodeError):
                continue
            fixed = content.replace("ThreadINGHTTPServer", "ThreadingHTTPServer")
            if fixed != content:
                patches[relative] = fixed
        return patches
