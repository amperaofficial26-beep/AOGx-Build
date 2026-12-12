from __future__ import annotations

from typing import Any

from ..providers.base import BudgetExceeded, NoProviderConfigured, ProviderError
from ..targets import get_target
from ..utils import derive_project_name, extract_json, json_dumps, slugify
from .base import AgentContext, BaseAgent


class ProjectManagerAgent(BaseAgent):
    role = "project_manager"

    def run(self, context: AgentContext) -> dict[str, Any]:
        instruction = context.project["instruction"]
        requirements = context.project.get("requirements") or []
        specification = self._deterministic_spec(context)
        if context.providers.has_route("reasoning") or context.providers.has_route("general"):
            capability = "reasoning" if context.providers.has_route("reasoning") else "general"
            context.event("provider_request", f"Project Manager meminta model {capability} untuk spesifikasi.")
            try:
                response = context.providers.complete(
                    capability,
                    [
                        {"role": "system", "content": "You are a senior project manager. Return ONLY valid JSON with keys name, summary, app_type, target_users, features, assumptions, acceptance_criteria. Acceptance criteria must be concrete and testable. Do not invent user requirements."},
                        {"role": "user", "content": f"Instruction:\n{instruction}\n\nAdditional requirements:\n{json_dumps(requirements)}\n\nTarget: {context.project['target']}"},
                    ],
                    project_id=context.project_id,
                    task_id=context.task_id,
                    max_tokens=5000,
                    temperature=0.2,
                )
                candidate = extract_json(response.text)
                specification = self._validate_ai_spec(candidate, specification)
                context.metadata["ai_used"] = True
                context.metadata["provider"] = response.provider
                context.metadata["model"] = response.model
                context.event("provider_success", f"Spesifikasi diperkuat oleh {response.provider}/{response.model}.", data={"provider": response.provider, "model": response.model})
            except BudgetExceeded:
                raise
            except (NoProviderConfigured, ProviderError, ValueError, TypeError) as exc:
                context.event("provider_fallback", f"Model tidak digunakan; spesifikasi deterministik tetap dibuat. Alasan: {exc}", level="warning")
        else:
            context.event("mode_selected", "Tidak ada route AI terkonfigurasi. Project Manager menjalankan analisis requirement deterministik.", data={"mode": "deterministic"})
        return {"specification": specification, "mode": "ai" if context.metadata.get("ai_used") else "deterministic", "provider": context.metadata.get("provider"), "model": context.metadata.get("model")}

    def _validate_ai_spec(self, candidate: Any, fallback: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(candidate, dict):
            raise TypeError("Specification must be an object")
        features = candidate.get("features")
        if not isinstance(features, list) or not features:
            raise ValueError("Specification must include features")
        result = dict(fallback)
        result.update(
            {
                "name": str(candidate.get("name") or fallback["name"])[:120],
                "summary": str(candidate.get("summary") or fallback["summary"])[:500],
                "app_type": str(candidate.get("app_type") or fallback["app_type"])[:120],
                "target_users": [str(item)[:200] for item in candidate.get("target_users", [])][:20],
                "features": [str(item)[:300] for item in features if str(item).strip()][:40],
                "assumptions": [str(item)[:500] for item in candidate.get("assumptions", []) if str(item).strip()][:20],
            }
        )
        criteria = candidate.get("acceptance_criteria") or []
        if isinstance(criteria, list) and criteria:
            normalized = []
            for index, item in enumerate(criteria[:40], start=1):
                if isinstance(item, dict):
                    normalized.append({"id": f"AC-{index:03d}", "description": str(item.get("description") or item.get("criterion") or item)[:500], "kind": "acceptance"})
                else:
                    normalized.append({"id": f"AC-{index:03d}", "description": str(item)[:500], "kind": "acceptance"})
            result["acceptance_criteria"] = normalized
        return result

    def _deterministic_spec(self, context: AgentContext) -> dict[str, Any]:
        text = (context.project["instruction"] + " " + " ".join(context.project.get("requirements") or [])).lower()
        target = get_target(context.project["target"])
        features: list[str] = []
        rules = [
            (("dashboard", "ringkasan", "beranda"), "Dashboard ringkasan"),
            (("pemasukan", "income", "pendapatan"), "Pencatatan pemasukan"),
            (("pengeluaran", "expense"), "Pencatatan pengeluaran"),
            (("kategori", "category"), "Kategori transaksi"),
            (("riwayat", "history", "transaksi", "transaction"), "Riwayat transaksi"),
            (("statistik", "statistic", "grafik", "chart", "analisis"), "Statistik dan grafik"),
            (("permanen", "persistent", "penyimpanan", "database", "sqlite", "localstorage"), "Penyimpanan data permanen"),
            (("responsif", "responsive", "mobile"), "Tampilan responsif"),
            (("login", "autentikasi", "auth"), "Autentikasi pengguna"),
        ]
        for keywords, feature in rules:
            if any(keyword in text for keyword in keywords):
                features.append(feature)
        for requirement in context.project.get("requirements") or []:
            if requirement not in features:
                features.append(requirement)
        if not features:
            features = ["Dashboard responsif", "Penyimpanan data permanen"]
        name = context.project.get("name") or self._infer_name(context.project["instruction"], target.name)
        slug = slugify(name)
        acceptance = [
            {"id": "AC-001", "description": "Struktur aplikasi dan entry point lengkap; dijalankan dan diverifikasi manual oleh pengguna.", "kind": "manual"},
            {"id": "AC-002", "description": "File proyek, manifest, README, dan panduan deployment tersedia.", "kind": "files"},
        ]
        for index, feature in enumerate(features, start=3):
            acceptance.append({"id": f"AC-{index:03d}", "description": f"{feature} diimplementasikan dan diverifikasi oleh analisis kode.", "kind": "feature"})
        assumptions = [
            f"Target awal menggunakan {target.name}.",
            "Tidak ada tindakan push atau deployment eksternal tanpa persetujuan pengguna.",
        ]
        if "autentikasi" in text or "login" in text:
            assumptions.append("Autentikasi memerlukan konfigurasi penyedia identitas tambahan sebelum rilis publik.")
        return {
            "name": name,
            "slug": slug,
            "summary": context.project["instruction"][:500],
            "instruction": context.project["instruction"],
            "app_type": "financial dashboard" if any(word in text for word in ("tabungan", "saldo", "keuangan", "saving")) else "web application",
            "target_users": ["Pengguna akhir sesuai instruksi proyek"],
            "features": features,
            "requirements": context.project.get("requirements") or [],
            "assumptions": assumptions,
            "acceptance_criteria": acceptance,
        }

    @staticmethod
    def _infer_name(instruction: str, target_name: str) -> str:
        # Satu sumber kebenaran untuk penamaan: jangan menyalin perintah mentah
        # ("buatkan aplikasi chatbot") sebagai nama aplikasi.
        name = derive_project_name(instruction)
        if name == "Aplikasi Saya" and target_name:
            return f"Aplikasi {target_name.capitalize()}"
        return name
