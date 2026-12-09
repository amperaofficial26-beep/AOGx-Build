from __future__ import annotations

from typing import Any

from ..targets import get_target
from .base import AgentContext, BaseAgent


class IntegrationAgent(BaseAgent):
    role = "integration"

    def run(self, context: AgentContext) -> dict[str, Any]:
        adapter = get_target(context.project["target"])
        required = self._required_files(adapter.id)
        missing = [path for path in required if not (context.workdir / path).exists()]
        conflicts = context.metadata.get("conflicts", [])
        if conflicts:
            raise RuntimeError(f"Integration conflicts: {conflicts}")
        if missing:
            raise RuntimeError(f"Integrated project is missing required files: {', '.join(missing)}")
        files = sorted(
            str(path.relative_to(context.workdir))
            for path in context.workdir.rglob("*")
            if path.is_file() and not any(part in {".git", "node_modules", ".venv", ".aogi_deps", "__pycache__"} for part in path.parts)
        )
        context.event("integration_verified", f"{len(files)} file terintegrasi tanpa konflik.", data={"file_count": len(files)})
        return {"files": files, "missing": missing, "conflicts": conflicts, "status": "integrated"}

    @staticmethod
    def _required_files(target: str) -> list[str]:
        mapping = {
            "static-web": ["index.html", "styles.css", "app.js", "README.md", "DEPLOYMENT.md"],
            "streamlit-github": ["app.py", "storage.py", "requirements.txt", "README.md"],
            "flask": ["app.py", "storage.py", "requirements.txt", "templates/index.html", "README.md"],
            "fastapi": ["app.py", "storage.py", "requirements.txt", "static/index.html", "README.md"],
            "react": ["package.json", "index.html", "src/App.jsx", "src/main.jsx", "README.md"],
            "nextjs": ["package.json", "app/page.js", "app/layout.js", "README.md"],
        }
        return mapping.get(target, ["README.md"])
