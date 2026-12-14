from __future__ import annotations

import re
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from ..providers.base import BudgetExceeded, NoProviderConfigured, ProviderError
from ..skills import skill_prompt_section, skills_for
from ..targets import get_target
from ..utils import extract_json, json_dumps
from .base import AgentContext, BaseAgent


def developer_system_prompt(target: str | None = None) -> str:
    """System prompt Developer: kontrak mutu + skill pack profesional."""
    return (
        "You are a senior software engineer. Return ONLY valid JSON in the form {\"files\": [{\"path\": \"relative/path\", \"content\": \"complete file content\"}]}. Generate complete, runnable files. Never include API keys or secrets. Only write paths you own. "
        "Quality requirements: "
        "(1) persist application data through the provided storage/database layer so it survives restarts — never keep application data only in web session state; "
        "(2) validate every input and defensively format every displayed value (safe lookups, type coercion, sensible defaults) — never assume stored data is well-formed; "
        "(3) handle storage/database errors explicitly and surface clear messages to the user instead of crashing; "
        "(4) build file and database paths from fixed, resolved base directories — never construct paths from user input or unvalidated environment variables; "
        "(5) define date/time formats as named constants (e.g. DATE_FORMAT = '%Y-%m-%d') and use them consistently; "
        "(6) include unit tests that assert behavior AND derived fields such as created_at timestamps."
        + skill_prompt_section("developer", target)
    )


class DeveloperAgent(BaseAgent):
    role = "developer"

    def run(self, context: AgentContext) -> dict[str, Any]:
        adapter = get_target(context.project["target"])
        owned_paths = context.task.get("owned_paths") or []
        generated: dict[str, str] = {}
        provider_used = None
        model_used = None
        mode = "deterministic"
        applied_skills = skills_for("developer", adapter.id)
        if applied_skills:
            context.event(
                "skills_applied",
                "Skill pack profesional diterapkan: " + ", ".join(skill.name for skill in applied_skills),
                data={"skills": [skill.id for skill in applied_skills]},
            )
        if context.providers.has_route("coding"):
            context.event("code_generation_started", f"Developer meminta model coding untuk {len(owned_paths)} path yang dimiliki.")
            try:
                response = context.providers.complete(
                    "coding",
                    [
                        {"role": "system", "content": developer_system_prompt(adapter.id)},
                        {"role": "user", "content": f"Target: {adapter.name}\nOwned paths: {json_dumps(owned_paths)}\nSpecification:\n{json_dumps(context.specification)}\nArchitecture:\n{json_dumps(context.architecture)}"},
                    ],
                    project_id=context.project_id,
                    task_id=context.task_id,
                    max_tokens=14000,
                    temperature=0.2,
                )
                generated = self._parse_files(response.text, owned_paths)
                provider_used = response.provider
                model_used = response.model
                mode = "ai"
                context.event("code_generation_completed", f"{len(generated)} file dihasilkan oleh {provider_used}/{model_used}.", data={"provider": provider_used, "model": model_used, "files": len(generated)})
            except BudgetExceeded:
                raise
            except (NoProviderConfigured, ProviderError, ValueError, TypeError) as exc:
                context.event("provider_fallback", f"Generasi AI gagal; generator target deterministik digunakan. Alasan: {exc}", level="warning")
        if not generated:
            mode = "deterministic"
            context.event("template_generation_started", f"Menghasilkan aplikasi nyata menggunakan target adapter {adapter.id}.")
            with tempfile.TemporaryDirectory(prefix="aogi-generate-", dir=context.workdir) as temporary:
                temp_path = Path(temporary)
                all_files = adapter.generate(temp_path, context.specification, context.architecture)
                for relative in all_files:
                    if self._allowed(relative, owned_paths):
                        source = temp_path / relative
                        if source.is_file():
                            generated[relative] = source.read_text(encoding="utf-8")
            context.event("template_generation_completed", f"{len(generated)} file ditulis oleh generator target.", data={"files": sorted(generated)})
        if not generated:
            raise RuntimeError("Developer did not produce any files inside its owned paths")
        for relative, content in generated.items():
            if not self._allowed(relative, owned_paths):
                continue
            if self._looks_like_secret(content):
                raise RuntimeError(f"Refusing to write suspected credential to {relative}")
            path = self._safe_path(context.workdir, relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return {"files": sorted(generated), "mode": mode, "provider": provider_used, "model": model_used}

    @staticmethod
    def _allowed(relative: str, owned_paths: list[str]) -> bool:
        normalized = relative.replace("\\", "/")
        while normalized.startswith("./"):
            normalized = normalized[2:]
        normalized = normalized.lstrip("/")
        for owned in owned_paths:
            prefix = owned.replace("\\", "/").rstrip("/")
            if normalized == prefix or normalized.startswith(prefix + "/"):
                return True
        return False

    @staticmethod
    def _safe_path(root: Path, relative: str) -> Path:
        pure = PurePosixPath(relative.replace("\\", "/"))
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(f"Unsafe file path: {relative}")
        path = (root / Path(*pure.parts)).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError(f"Path escapes workspace: {relative}")
        return path

    @classmethod
    def _parse_files(cls, text: str, owned_paths: list[str]) -> dict[str, str]:
        payload = extract_json(text)
        if isinstance(payload, dict) and isinstance(payload.get("files"), list):
            items = payload["files"]
        elif isinstance(payload, dict) and "files" in payload and isinstance(payload["files"], dict):
            items = [{"path": path, "content": content} for path, content in payload["files"].items()]
        elif isinstance(payload, dict):
            items = [{"path": path, "content": content} for path, content in payload.items()]
        else:
            raise ValueError("Developer output must be a JSON object")
        files: dict[str, str] = {}
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not isinstance(item.get("content"), str):
                raise TypeError("Each generated file requires path and content")
            relative = item["path"].replace("\\", "/")
            while relative.startswith("./"):
                relative = relative[2:]
            relative = relative.lstrip("/")
            cls._safe_path(Path("."), relative)
            if not cls._allowed(relative, owned_paths):
                continue
            if len(item["content"]) > 500000:
                raise ValueError(f"Generated file is too large: {relative}")
            files[relative] = item["content"]
            if len(files) > 250:
                raise ValueError("Too many generated files")
        return files

    @staticmethod
    def _looks_like_secret(content: str) -> bool:
        patterns = [r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}", r"(?<![A-Za-z0-9])tvly-[A-Za-z0-9_-]{20,}", r"(?<![A-Za-z0-9])AIza[A-Za-z0-9_-]{30,}"]
        return any(re.search(pattern, content) for pattern in patterns)
