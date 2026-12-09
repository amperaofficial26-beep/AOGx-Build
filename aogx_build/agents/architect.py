from __future__ import annotations

from typing import Any

from ..providers.base import BudgetExceeded, NoProviderConfigured, ProviderError
from ..targets import get_target
from ..utils import extract_json, json_dumps
from .base import AgentContext, BaseAgent


class ArchitectAgent(BaseAgent):
    role = "architect"

    def run(self, context: AgentContext) -> dict[str, Any]:
        adapter = get_target(context.project["target"])
        architecture = adapter.architecture(context.specification)
        architecture["target"] = adapter.id
        architecture["acceptance_criteria"] = context.specification.get("acceptance_criteria", [])
        used_ai = False
        if context.providers.has_route("reasoning") or context.providers.has_route("general"):
            capability = "reasoning" if context.providers.has_route("reasoning") else "general"
            try:
                response = context.providers.complete(
                    capability,
                    [
                        {"role": "system", "content": "You are a software architect. Return ONLY valid JSON. Preserve the selected target framework. Provide folder_structure, dependencies, data_model, api_endpoints, security, risks, and implementation_notes. Do not invent provider APIs."},
                        {"role": "user", "content": f"Specification:\n{json_dumps(context.specification)}\n\nBaseline architecture:\n{json_dumps(architecture)}\n\nResearch sources are available in the project memory."},
                    ],
                    project_id=context.project_id,
                    task_id=context.task_id,
                    max_tokens=5000,
                    temperature=0.2,
                )
                recommendations = extract_json(response.text)
                if not isinstance(recommendations, dict):
                    raise TypeError("Architecture must be an object")
                architecture["ai_recommendations"] = recommendations
                architecture["reviewed_by"] = {"provider": response.provider, "model": response.model}
                if isinstance(recommendations.get("data_model"), dict):
                    architecture["data_model"].update(recommendations["data_model"])
                if isinstance(recommendations.get("dependencies"), dict):
                    architecture["dependencies"].update(recommendations["dependencies"])
                if isinstance(recommendations.get("api_endpoints"), list):
                    architecture["api_endpoints"] = recommendations["api_endpoints"][:100]
                if isinstance(recommendations.get("security"), list):
                    architecture["security"] = [str(item)[:500] for item in recommendations["security"]][:50]
                used_ai = True
                context.event("architecture_reviewed", f"Arsitektur ditinjau oleh {response.provider}/{response.model}.", data={"provider": response.provider, "model": response.model})
            except BudgetExceeded:
                raise
            except (NoProviderConfigured, ProviderError, ValueError, TypeError) as exc:
                context.event("provider_fallback", f"Arsitektur dasar target tetap digunakan. Alasan: {exc}", level="warning")
        else:
            context.event("architecture_created", "Arsitektur deterministik dibuat dari target adapter resmi proyek.", data={"framework": architecture["framework"]})
        return {"architecture": architecture, "mode": "ai" if used_ai else "deterministic"}
