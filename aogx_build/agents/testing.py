from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from ..db import db
from ..providers.base import BudgetExceeded, NoProviderConfigured, ProviderError
from ..skills import skill_prompt_section
from ..utils import IGNORED_DIRS, NON_CODE_DIRS, extract_json, extract_json_lenient, is_code_path, json_dumps, new_id, now_iso, truncate
from .base import AgentContext, BaseAgent

SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".json"}


class TestingEngineerAgent(BaseAgent):
    """Analisis kode mendalam tanpa pernah menjalankan aplikasi (tanpa sandbox).

    Dua lapis analisis:
    1. Analisis statis deterministik: syntax Python (AST), validitas JSON, integritas
       struktur file, keseimbangan kurung JS/CSS (heuristik), marker fitur spesifikasi,
       serta pemeriksaan viewport/responsive.
    2. Analisis mendalam oleh model AI bila route review dikonfigurasi: kode dibaca
       per fungsi, alur data dilogika, dan error/bug potensial diprediksi tanpa
       klaim bahwa aplikasi pernah dijalankan.

    Temuan blocking (critical/high) menjadi bug dan memicu loop perbaikan
    debugging -> analisis ulang -> review sampai tidak ada temuan blocking
    atau budget iterasi habis.
    """

    role = "testing_engineer"

    def run(self, context: AgentContext) -> dict[str, Any]:
        context.event(
            "analysis_started",
            "Analisis kode dimulai tanpa menjalankan aplikasi (tanpa sandbox).",
        )
        results: list[dict[str, Any]] = []
        results.extend(self._structural_checks(context))
        results.extend(self._feature_static_checks(context))
        results.append(self._ui_static_check(context))
        ai_status = "skipped"
        provider = None
        model = None
        if context.providers.has_route("review"):
            ai_record, ai_status, provider, model = self._ai_deep_analysis(context)
            results.append(ai_record)
        else:
            context.event(
                "ai_analysis_skipped",
                "Route review belum dikonfigurasi; analisis AI dilewati dan analisis statis tetap dijalankan.",
                level="warning",
            )
        failures = [item for item in results if item["status"] == "failed"]
        warnings = [item for item in results if item["status"] == "warning"]
        # Record analysis-ai adalah bukti analisis, bukan bug tambahan: setiap
        # temuan di dalamnya sudah disimpan sebagai bug tersendiri lewat
        # _save_bug. Membuat bug "analysis-ai failed" dari record yang sama
        # hanya menduplikasi temuan yang sudah ada dan melipatgandakan hitungan
        # kegagalan, jadi record itu tidak pernah diubah menjadi bug di sini.
        for failure in failures:
            if failure.get("category") == "analysis-ai":
                continue
            self._create_bug(context, failure, severity="high")
        for warning in warnings:
            if warning.get("category") == "analysis-ai":
                continue
            self._create_bug(context, warning, severity="medium")
        status = "failed" if failures else "passed"
        summary = {
            "total": len([item for item in results if item["status"] != "skipped"]),
            "passed": len([item for item in results if item["status"] == "passed"]),
            "failed": len(failures),
            "warning": len(warnings),
            "skipped": len([item for item in results if item["status"] == "skipped"]),
        }
        context.event(
            "analysis_completed",
            f"Analisis selesai: {summary['passed']} lulus, {summary['failed']} gagal, {summary['warning']} peringatan. Aplikasi tidak dijalankan.",
            level="error" if failures else "info",
            data=summary,
        )
        output: dict[str, Any] = {
            "status": status,
            "summary": summary,
            "results": results,
            "ai_status": ai_status,
            "execution": "none",
            "mode": "static+ai"
            if str(ai_status).startswith("completed")
            else "static-only",
        }
        if provider:
            output["provider"] = provider
            output["model"] = model
        return output

    # ------------------------------------------------------------------
    # Deterministic static analysis (no execution of generated code)
    # ------------------------------------------------------------------
    def _structural_checks(self, context: AgentContext) -> list[dict[str, Any]]:
        python_errors: list[str] = []
        json_errors: list[str] = []
        empty_files: list[str] = []
        imbalances: list[str] = []
        scanned = 0
        for path in sorted(context.workdir.rglob("*")):
            if not path.is_file():
                continue
            relative_path = path.relative_to(context.workdir)
            if any(part in IGNORED_DIRS or part.lower() in NON_CODE_DIRS for part in relative_path.parts):
                continue
            relative = str(relative_path)
            suffix = path.suffix.lower()
            if suffix not in SOURCE_SUFFIXES:
                continue
            scanned += 1
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if not content.strip():
                empty_files.append(relative)
                continue
            if suffix == ".py":
                try:
                    ast.parse(content, filename=relative)
                except SyntaxError as exc:
                    python_errors.append(f"{relative}:{exc.lineno or 0}: {exc.msg}")
            elif suffix == ".json":
                try:
                    json.loads(content)
                except ValueError as exc:
                    json_errors.append(f"{relative}: {exc}")
            elif suffix in {".js", ".jsx", ".ts", ".tsx"}:
                issue = self._balance_issue(content, js=True)
                if issue:
                    imbalances.append(f"{relative}: {issue}")
            elif suffix == ".css":
                issue = self._balance_issue(content, js=False)
                if issue:
                    imbalances.append(f"{relative}: {issue}")
        records = [
            self._save(
                context,
                category="analysis-static",
                command=["analyze", "python-syntax"],
                status="failed" if python_errors else "passed",
                output=(
                    "Python files scanned without execution.\n"
                    + (
                        "\n".join(python_errors)
                        if python_errors
                        else "No syntax errors found via AST parse."
                    )
                ),
            ),
            self._save(
                context,
                category="analysis-static",
                command=["analyze", "json-validity"],
                status="failed" if json_errors else "passed",
                output=(
                    "JSON files parsed as data only.\n"
                    + (
                        "\n".join(json_errors)
                        if json_errors
                        else "All JSON files are valid."
                    )
                ),
            ),
            self._save(
                context,
                category="analysis-static",
                command=["analyze", "source-integrity"],
                status="failed" if empty_files else "passed",
                output=(
                    f"Source files scanned: {scanned}.\n"
                    + (
                        f"Empty source files: {', '.join(empty_files)}"
                        if empty_files
                        else "No empty source files."
                    )
                ),
            ),
            self._save(
                context,
                category="analysis-static",
                command=["analyze", "js-css-balance"],
                status="failed" if imbalances else "passed",
                output=(
                    "Heuristic bracket balance after stripping strings/comments (no code executed).\n"
                    + (
                        ("\n".join(imbalances))
                        if imbalances
                        else "Brackets and braces are balanced."
                    )
                ),
            ),
        ]
        return records

    @staticmethod
    def _balance_issue(text: str, js: bool = True) -> str | None:
        """Single-pass lexer: brackets balanced outside strings, comments and (for JS) regex literals.

        `<` sengaja tidak dianggap awalan regex literal: di JSX, `</div>` dan
        `/>` dulu terbaca sebagai awal regex sehingga bracket sesudahnya
        (`)}` pada `</button>)}`) ikut tertelan dan file yang valid dilaporkan
        tidak seimbang — build React/Next.js jadi gagal total karena temuan
        blocking palsu.
        """
        pairs = {")": "(", "]": "[", "}": "{"}
        opening = set(pairs.values())
        regex_prefix = "(,=:[!&|?{};\n+-*%>~^"
        stack: list[str] = []
        prev = ""
        index = 0
        length = len(text)
        while index < length:
            char = text[index]
            if js and char == "/" and text.startswith("//", index):
                newline = text.find("\n", index)
                index = length if newline == -1 else newline + 1
                continue
            if char == "/" and text.startswith("/*", index):
                end = text.find("*/", index + 2)
                index = length if end == -1 else end + 2
                continue
            if char in "\"'`":
                quote = char
                index += 1
                while index < length:
                    current = text[index]
                    if current == "\\":
                        index += 2
                        continue
                    if current == quote:
                        break
                    if quote != "`" and current == "\n":
                        break
                    index += 1
                index += 1
                prev = quote
                continue
            if js and char == "/" and (prev == "" or prev in regex_prefix):
                index += 1
                in_class = False
                while index < length:
                    current = text[index]
                    if current == "\\":
                        index += 2
                        continue
                    if current == "[":
                        in_class = True
                    elif current == "]":
                        in_class = False
                    elif current == "/" and not in_class or current == "\n":
                        break
                    index += 1
                while index < length and text[index].isalpha():
                    index += 1
                index += 1
                prev = "/"
                continue
            if char in opening:
                stack.append(char)
            elif char in pairs:
                if not stack or stack[-1] != pairs[char]:
                    return f"unmatched '{char}'"
                stack.pop()
            if not char.isspace():
                prev = char
            index += 1
        if stack:
            return f"unclosed '{stack[-1]}'"
        return None

    def _save(
        self,
        context: AgentContext,
        category: str,
        command: list[str],
        status: str,
        output: str,
    ) -> dict[str, Any]:
        test_id = new_id("test")
        exit_code = {"passed": 0, "warning": 0}.get(status, 1)
        db.insert(
            "test_runs",
            {
                "id": test_id,
                "project_id": context.project_id,
                "task_id": context.task_id,
                "iteration": context.project.get("iteration", 0),
                "command": json.dumps(
                    {
                        "category": category,
                        "command": command,
                        "backend": "static-analysis",
                    }
                ),
                "status": status,
                "exit_code": exit_code,
                "output": truncate(output, 100000),
                "duration_ms": 0,
                "created_at": now_iso(),
            },
        )
        return {
            "id": test_id,
            "category": category,
            "command": command,
            "status": status,
            "exit_code": exit_code,
            "duration_ms": 0,
            "output": truncate(output, 12000),
        }

    # ------------------------------------------------------------------
    # AI deep analysis: predict errors/bugs by reading the code
    # ------------------------------------------------------------------
    def _ai_deep_analysis(
        self, context: AgentContext
    ) -> tuple[dict[str, Any], str, str | None, str | None]:
        digest = self._file_digest(context.workdir)
        writer_provider = context.metadata.get("writer_provider")
        if not digest:
            record = self._save(
                context,
                category="analysis-ai",
                command=["analyze", "ai-deep-review"],
                status="skipped",
                output="No source files available for AI analysis.",
            )
            return record, "skipped:no-source", None, None
        try:
            response = context.providers.complete(
                "review",
                [
                    {
                        "role": "system",
                        "content": (
                            "You are a senior software analyst performing a deep static review of an application that has NOT been executed. "
                            "Read every file carefully: trace each function, data flow, state transitions, edge cases, and integration points. "
                            "Predict runtime errors, logic bugs, null/undefined access, off-by-one errors, broken persistence, race conditions, "
                            "security issues, and mismatches with the specification. "
                            "Only report an issue when you can describe a concrete failure scenario step by step (the specific input or sequence that breaks at runtime). "
                            "Do not report speculative hardening ideas, style preferences, or hypothetical misuse of trusted internal configuration "
                            "(environment variables, fixed file paths) unless user-controlled data can actually reach them. "
                            'Return ONLY valid JSON: {"findings": [{"severity": "critical|high|medium|low", "file": "relative/path", '
                            '"line": <int or null>, "title": "short", "description": "root cause and why it fails at runtime", '
                            '"recommendation": "concrete fix"}]}. '
                            "Return an empty findings list when the code is sound. "
                            "Never claim that you ran, tested, or executed anything, and never include secrets."
                            + skill_prompt_section("testing_engineer")
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Specification:\n{json_dumps(context.specification)}\n\n"
                            f"Architecture:\n{json_dumps(context.architecture)}\n\n"
                            f"Files:\n{json_dumps(digest)}"
                        ),
                    },
                ],
                project_id=context.project_id,
                task_id=context.task_id,
                max_tokens=6000,
                temperature=0.1,
                exclude_providers={writer_provider} if writer_provider else None,
            )
            payload, _ = extract_json_lenient(response.text)
            raw_findings = (
                payload.get("findings", []) if isinstance(payload, dict) else []
            )
            if not isinstance(raw_findings, list):
                raise TypeError("findings must be a list")
            # "info" dipakai untuk temuan non-kode (lihat penurunan severity di bawah).
            allowed = {"critical", "high", "medium", "low", "info"}
            findings: list[dict[str, Any]] = []
            for item in raw_findings[:30]:
                if not isinstance(item, dict):
                    continue
                severity = str(item.get("severity") or "medium").lower()
                file_value = item.get("file")
                # Temuan yang menunjuk dokumen bukan temuan kode: paling tinggi "info".
                if file_value and not is_code_path(str(file_value)):
                    severity = "info"
                findings.append(
                    {
                        "severity": severity if severity in allowed else "medium",
                        "file": file_value,
                        "line": item.get("line"),
                        "title": str(item.get("title") or "Analisis AI")[:300],
                        "description": str(item.get("description") or "")[:3000],
                        "recommendation": str(item.get("recommendation") or "")[:2000],
                        "source": "ai-analysis",
                    }
                )
            findings = self._dedupe_findings(findings)
            blocking = [
                item for item in findings if item["severity"] in {"critical", "high"}
            ]
            for finding in findings:
                self._save_bug(context, finding)
            output = (
                f"Deep static analysis by {response.provider}/{response.model} (no execution).\n"
                f"Findings: {len(findings)} ({len(blocking)} blocking).\n"
                + json_dumps(findings[:10])
            )
            record = self._save(
                context,
                category="analysis-ai",
                command=["analyze", "ai-deep-review"],
                status="failed" if blocking else "passed",
                output=output,
            )
            ai_status = f"completed:{response.provider}/{response.model}"
            context.event(
                "deep_analysis_completed",
                f"Analisis AI mendalam selesai: {len(findings)} temuan, {len(blocking)} blocking.",
                level="warning" if blocking else "info",
                data={
                    "provider": response.provider,
                    "model": response.model,
                    "findings": len(findings),
                    "blocking": len(blocking),
                },
            )
            return record, ai_status, response.provider, response.model
        except BudgetExceeded:
            raise
        except Exception as exc:  # noqa: BLE001 - kegagalan model tidak boleh menjatuhkan seluruh analisis
            # Setiap kegagalan AI (provider error, output kosong, JSON rusak,
            # respons di luar skema) dicatat sebagai "skipped" yang jujur:
            # pemeriksaan statis tetap menjadi bukti build dan tidak ada
            # temuan palsu yang dikarang dari kegagalan itu sendiri.
            record = self._save(
                context,
                category="analysis-ai",
                command=["analyze", "ai-deep-review"],
                status="skipped",
                output=f"AI deep analysis unavailable: {type(exc).__name__}: {exc}",
            )
            context.event(
                "ai_analysis_unavailable",
                f"Analisis AI tidak tersedia; pemeriksaan statis tetap menjadi bukti. Alasan: {exc}",
                level="warning",
            )
            return record, f"unavailable:{exc}", None, None

    @staticmethod
    def _dedupe_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Gabungkan temuan kembar (judul + berkas + baris sama) jadi satu."""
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

    def _save_bug(self, context: AgentContext, finding: dict[str, Any]) -> None:
        db.insert(
            "bugs",
            {
                "id": new_id("bug"),
                "project_id": context.project_id,
                "task_id": context.task_id,
                "title": finding["title"],
                "description": finding["description"],
                "severity": finding["severity"],
                "status": "open",
                "file_path": finding.get("file"),
                "line_number": finding.get("line"),
                "solution": finding.get("recommendation"),
                "created_at": now_iso(),
            },
        )

    # ------------------------------------------------------------------
    # Spec/UI static evidence (unchanged approach, no execution)
    # ------------------------------------------------------------------
    def _ui_static_check(self, context: AgentContext) -> dict[str, Any]:
        target = context.project["target"]
        if target == "streamlit-github":
            app_source = (
                (context.workdir / "app.py").read_text(
                    encoding="utf-8", errors="ignore"
                )
                if (context.workdir / "app.py").exists()
                else ""
            )
            has_layout = "st.set_page_config" in app_source and "layout=" in app_source
            has_columns = "st.columns" in app_source
            passed = has_layout and has_columns
            output = f"Streamlit page config: {has_layout}\nResponsive columns: {has_columns}\nNote: static inspection, not a visual browser test."
            return self._save(
                context,
                category="ui-static",
                command=["inspect", "streamlit-layout"],
                status="passed" if passed else "failed",
                output=output,
            )
        if target in {"fastapi", "flask"}:
            html_files = list((context.workdir / "templates").glob("*.html")) + list(
                (context.workdir / "static").glob("*.html")
            )
        else:
            html_files = list(context.workdir.glob("*.html"))
        css_files = list(context.workdir.rglob("*.css"))
        has_viewport = any(
            'name="viewport"' in path.read_text(encoding="utf-8", errors="ignore")
            for path in html_files
        )
        if target == "nextjs":
            layout = context.workdir / "app" / "layout.js"
            has_viewport = (
                layout.exists()
                and "viewport" in layout.read_text(encoding="utf-8", errors="ignore")
                and "device-width"
                in layout.read_text(encoding="utf-8", errors="ignore")
            )
        has_responsive = any(
            "@media" in path.read_text(encoding="utf-8", errors="ignore")
            for path in css_files
        )
        passed = has_viewport and has_responsive
        output = f"HTML files: {len(html_files)}\nViewport meta: {has_viewport}\nResponsive CSS media queries: {has_responsive}\nNote: static inspection, not a visual browser test."
        return self._save(
            context,
            category="ui-static",
            command=["inspect", "viewport", "responsive-css"],
            status="passed" if passed else "failed",
            output=output,
        )

    def _feature_static_checks(self, context: AgentContext) -> list[dict[str, Any]]:
        source_parts = []
        for path in context.workdir.rglob("*"):
            if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
                continue
            relative_path = path.relative_to(context.workdir)
            if any(part in IGNORED_DIRS for part in relative_path.parts):
                continue
            if path.stat().st_size <= 300000:
                source_parts.append(path.read_text(encoding="utf-8", errors="ignore"))
        source = "\n".join(source_parts).lower()
        markers = {
            "dashboard": ["dashboard", "stats", "ringkasan"],
            "pemasukan": ["income", "pemasukan"],
            "pengeluaran": ["expense", "pengeluaran"],
            "kategori": ["category", "kategori"],
            "riwayat": ["history", "transaction", "riwayat"],
            "statistik": ["chart", "stat", "grafik"],
            "penyimpanan": ["localstorage", "sqlite", "storage", "database"],
            "responsif": ["@media", "responsive", "st.columns", "layout='wide'"],
            "autentikasi": ["login", "auth", "password"],
        }
        records = []
        for feature in context.specification.get("features", []):
            feature_lower = str(feature).lower()
            candidates = next(
                (values for key, values in markers.items() if key in feature_lower),
                None,
            )
            if candidates:
                passed = any(marker in source for marker in candidates)
            else:
                tokens = [
                    token
                    for token in re.findall(r"[a-zA-Z]{4,}", feature_lower)
                    if token not in {"dengan", "dan", "yang", "untuk", "data", "fitur"}
                ]
                passed = any(token in source for token in tokens) if tokens else True
            output = f"Feature: {feature}\nStatic implementation markers found: {passed}\nNote: static evidence; no code was executed."
            records.append(
                self._save(
                    context,
                    category="feature-static",
                    command=["inspect", "feature", str(feature)],
                    status="passed" if passed else "failed",
                    output=output,
                )
            )
        return records

    @staticmethod
    def _file_digest(root: Path) -> list[dict[str, Any]]:
        digest = []
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            relative_path = path.relative_to(root)
            if any(part in IGNORED_DIRS or part.lower() in NON_CODE_DIRS for part in relative_path.parts):
                continue
            if path.stat().st_size > 100000:
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            digest.append({"path": str(relative_path), "content": content[:30000]})
        return digest[:120]

    @staticmethod
    def _create_bug(
        context: AgentContext, failure: dict[str, Any], severity: str = "high"
    ) -> None:
        title = f"{failure['category']} failed: {' '.join(str(part) for part in failure['command'])}"
        db.insert(
            "bugs",
            {
                "id": new_id("bug"),
                "project_id": context.project_id,
                "test_run_id": failure["id"],
                "task_id": context.task_id,
                "title": title[:300],
                "description": failure.get("output", "")[:12000],
                "severity": severity,
                "status": "open",
                "created_at": now_iso(),
            },
        )
