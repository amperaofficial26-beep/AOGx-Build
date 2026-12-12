from __future__ import annotations

import random
import threading
import time
from typing import Any

from ..db import db
from ..security import SecretBox, mask_secret
from ..utils import json_dumps, json_loads, new_id, now_iso
from .base import BudgetExceeded, ChatResponse, NoProviderConfigured, ProviderError
from .cohere import CohereProvider
from .gemini import GeminiProvider
from .groq import GroqProvider
from .nvidia import NvidiaProvider
from .openrouter import OpenRouterProvider
from .tavily import TavilyClient
from .xkiro import XKiroProvider


def _looks_like_token_limit(message: str) -> bool:
    lowered = message.lower()
    return any(
        marker in lowered
        for marker in (
            "max_tokens",
            "max output",
            "maximum output",
            "maximum context",
            "too many tokens",
            "output limit",
            "reduce the length",
        )
    )


class ProviderManager:
    def __init__(self) -> None:
        self.secret_box = SecretBox()
        self.providers = {
            provider.id: provider
            for provider in (
                GroqProvider(),
                OpenRouterProvider(),
                XKiroProvider(),
                GeminiProvider(),
                NvidiaProvider(),
                CohereProvider(),
            )
        }
        self._semaphores = {provider_id: threading.BoundedSemaphore(4) for provider_id in self.providers}
        self._rate_locks = {provider_id: threading.Lock() for provider_id in self.providers}
        self._next_request = {provider_id: 0.0 for provider_id in self.providers}
        self._model_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._cache_seconds = 300

    def _setting(self, key: str) -> str | None:
        row = db.fetch_one("SELECT value_encrypted FROM settings WHERE key = ?", (key,))
        if not row or not row["value_encrypted"]:
            return None
        return self.secret_box.decrypt(row["value_encrypted"])

    def _set_setting(self, key: str, value: str | None) -> None:
        existing = db.fetch_one("SELECT key FROM settings WHERE key = ?", (key,))
        encrypted = self.secret_box.encrypt(value) if value is not None else None
        if existing:
            db.update("settings", {"value_encrypted": encrypted, "updated_at": now_iso()}, {"key": key})
        else:
            db.insert("settings", {"key": key, "value_encrypted": encrypted, "updated_at": now_iso()})

    def get_api_key(self, provider_id: str) -> str | None:
        return self._setting(f"provider:{provider_id}:api_key")

    def set_credentials(self, provider_id: str, api_key: str | None, enabled: bool = True, clear_key: bool = False) -> None:
        if provider_id not in self.providers and provider_id != "tavily":
            raise ValueError("Unknown provider")
        if clear_key:
            self._set_setting(f"provider:{provider_id}:api_key", None)
        elif api_key:
            self._set_setting(f"provider:{provider_id}:api_key", api_key.strip())
        self._set_setting(f"provider:{provider_id}:enabled", "1" if enabled else "0")
        self._set_setting(f"provider:{provider_id}:status", "not_tested" if self.get_api_key(provider_id) else "unconfigured")
        self._model_cache.pop(provider_id, None)

    def is_enabled(self, provider_id: str) -> bool:
        return self._setting(f"provider:{provider_id}:enabled") != "0"

    def configured_providers(self) -> list[str]:
        return [provider_id for provider_id in self.providers if self.get_api_key(provider_id) and self.is_enabled(provider_id)]

    MODEL_DENY_TOKENS = ("embed", "rerank", "whisper", "tts", "guard", "moderation", "dall", "stable-diffusion", "upscal", "ocr")
    MODEL_PREFERENCES = {
        "coding": ("coder", "gpt-oss", "qwen", "gemini", "command", "gpt-4", "llama"),
        "reasoning": ("gemini", "gpt-oss", "command", "gpt-4", "qwen", "llama"),
        "review": ("gemini", "gpt-oss", "command", "gpt-4", "llama", "qwen"),
        "general": ("gpt-oss", "gemini", "command", "gpt-4", "llama", "qwen"),
        "chat": ("gpt-oss", "gemini", "command", "gpt-4", "llama", "qwen"),
        "vision": ("gemini", "vision", "command"),
    }

    def pick_model(self, models: list[dict[str, Any]], capability: str) -> str | None:
        """Pilih model chat yang wajar dari katalog provider.

        Dipakai untuk route otomatis: nama model bisa berubah/dipensiunkan
        kapan saja, jadi jangan bergantung pada satu id statis. Model
        embedding/rerank/audio dibuang dulu.
        """
        usable = [
            str(model.get("id") or "")
            for model in models
            if model.get("id") and not any(token in str(model["id"]).lower() for token in self.MODEL_DENY_TOKENS)
        ]
        if not usable:
            return None
        for preference in self.MODEL_PREFERENCES.get(capability, ()):
            for model_id in usable:
                if preference in model_id.lower():
                    return model_id
        return usable[0]

    def refresh_auto_route(self, capability: str) -> bool:
        """Perbarui model pada route otomatis dengan katalog asli provider."""
        routes = self.get_routes()
        route = routes.get(capability)
        if not isinstance(route, dict) or not route.get("auto"):
            return False
        changed = False
        for item in [route, *route.get("fallbacks", [])]:
            provider_id = item.get("provider")
            if provider_id not in self.providers:
                continue
            try:
                models = self.list_models(provider_id)
            except (ProviderError, NoProviderConfigured):
                continue
            chosen = self.pick_model(models, capability)
            if chosen and chosen != item.get("model"):
                item["model"] = chosen
                changed = True
        if changed:
            routes[capability] = route
            self.set_routes(routes)
        return changed

    def get_routes(self) -> dict[str, dict[str, Any]]:
        return json_loads(self._setting("provider:routes"), {}) or {}

    def set_routes(self, routes: dict[str, dict[str, Any]]) -> None:
        self._set_setting("provider:routes", json_dumps(routes))

    def route_for(self, capability: str) -> dict[str, Any] | None:
        return self.get_routes().get(capability)

    def has_route(self, capability: str) -> bool:
        route = self.route_for(capability)
        return bool(route and self._candidates(route).keys())

    def _candidates(self, route: dict[str, Any]) -> dict[tuple[str, str], None]:
        candidates: dict[tuple[str, str], None] = {}
        items = [route, *route.get("fallbacks", [])]
        for item in items:
            provider_id = item.get("provider")
            model = item.get("model")
            if provider_id in self.providers and model and self.get_api_key(provider_id) and self.is_enabled(provider_id):
                candidates[(provider_id, model)] = None
        return candidates

    def _wait_for_slot(self, provider_id: str) -> None:
        with self._rate_locks[provider_id]:
            delay = self._next_request[provider_id] - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._next_request[provider_id] = time.monotonic() + 0.15

    def list_models(self, provider_id: str, force: bool = False) -> list[dict[str, Any]]:
        if provider_id not in self.providers:
            raise ValueError("Unknown provider")
        api_key = self.get_api_key(provider_id)
        if not api_key:
            raise NoProviderConfigured(f"{self.providers[provider_id].name} is not configured")
        cached = self._model_cache.get(provider_id)
        if not force and cached and time.monotonic() - cached[0] < self._cache_seconds:
            return cached[1]
        models = [model.as_dict() for model in self.providers[provider_id].list_models(api_key)]
        self._model_cache[provider_id] = (time.monotonic(), models)
        self._set_setting(f"provider:{provider_id}:status", "connected")
        self._set_setting(f"provider:{provider_id}:last_error", "")
        return models

    def test_connection(self, provider_id: str) -> dict[str, Any]:
        try:
            if provider_id == "tavily":
                client = self.get_tavily()
                if not client:
                    raise NoProviderConfigured("Tavily is not configured")
                result = client.search("AOGI Build connectivity test", max_results=1, search_depth="basic")
                count = len(result.get("results", []))
                self._set_setting("provider:tavily:status", "connected")
                self._set_setting("provider:tavily:last_error", "")
                return {"provider": provider_id, "status": "connected", "result_count": count}
            models = self.list_models(provider_id, force=True)
            return {"provider": provider_id, "status": "connected", "model_count": len(models), "models": models[:20]}
        except (ProviderError, NoProviderConfigured) as exc:
            self._set_setting(f"provider:{provider_id}:status", "error")
            self._set_setting(f"provider:{provider_id}:last_error", str(exc))
            return {"provider": provider_id, "status": "error", "error": str(exc)}

    def get_provider_view(self, provider_id: str) -> dict[str, Any]:
        api_key = self.get_api_key(provider_id)
        cached = self._model_cache.get(provider_id)
        if provider_id == "tavily":
            return {
                "id": "tavily",
                "name": "Tavily Research",
                "docs_url": "https://docs.tavily.com/documentation/api-reference/introduction",
                "configured": bool(api_key),
                "enabled": self.is_enabled(provider_id),
                "key_hint": mask_secret(api_key or ""),
                "capabilities": ["search", "extract", "crawl", "research"],
                "status": self._setting("provider:tavily:status") or ("not_tested" if api_key else "unconfigured"),
                "last_error": self._setting("provider:tavily:last_error") or None,
                "models": [],
            }
        provider = self.providers[provider_id]
        return {
            "id": provider_id,
            "name": provider.name,
            "docs_url": provider.docs_url,
            "configured": bool(api_key),
            "enabled": self.is_enabled(provider_id),
            "key_hint": mask_secret(api_key or ""),
            "capabilities": list(provider.capabilities),
            "status": self._setting(f"provider:{provider_id}:status") or ("not_tested" if api_key else "unconfigured"),
            "last_error": self._setting(f"provider:{provider_id}:last_error") or None,
            "models": cached[1] if cached else [],
        }

    def list_provider_views(self) -> list[dict[str, Any]]:
        return [*(self.get_provider_view(provider_id) for provider_id in self.providers), self.get_provider_view("tavily")]

    def get_tavily(self) -> TavilyClient | None:
        api_key = self.get_api_key("tavily")
        if not api_key or not self.is_enabled("tavily"):
            return None
        return TavilyClient(api_key)

    def _check_budget(self, project_id: str | None) -> None:
        if not project_id:
            return
        row = db.fetch_one("SELECT token_budget, monetary_budget, tokens_used, cost_used FROM projects WHERE id = ?", (project_id,))
        if not row:
            return
        if row["tokens_used"] >= row["token_budget"]:
            raise BudgetExceeded("Token budget exhausted")
        if row["monetary_budget"] > 0 and row["cost_used"] >= row["monetary_budget"]:
            raise BudgetExceeded("Monetary budget exhausted")

    def _record_usage(
        self,
        project_id: str | None,
        task_id: str | None,
        provider_id: str,
        model: str,
        capability: str,
        status: str,
        attempt: int,
        duration_ms: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost: float = 0,
        error: str | None = None,
    ) -> None:
        db.insert(
            "provider_usage",
            {
                "id": new_id("usage"),
                "project_id": project_id,
                "task_id": task_id,
                "provider": provider_id,
                "model": model,
                "capability": capability,
                "status": status,
                "attempt": attempt,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cost": cost,
                "duration_ms": duration_ms,
                "error": error,
                "created_at": now_iso(),
            },
        )

    def get_project_provider_view(self, project_id: str) -> dict[str, Any]:
        """Expose non-secret provider health/usage evidence for the dashboard."""
        usage = db.fetch_all(
            "SELECT provider, model, capability, status, COUNT(*) AS requests, "
            "SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens, "
            "SUM(cost) AS cost, SUM(duration_ms) AS duration_ms "
            "FROM provider_usage WHERE project_id = ? GROUP BY provider, model, capability, status "
            "ORDER BY MAX(created_at) DESC LIMIT 100",
            (project_id,),
        )
        return {"usage": [dict(row) for row in usage]}

    def complete(
        self,
        capability: str,
        messages: list[dict[str, Any]],
        project_id: str | None = None,
        task_id: str | None = None,
        max_tokens: int = 6000,
        temperature: float | None = None,
        max_retries: int = 2,
        exclude_providers: set[str] | None = None,
        _auto_retry: bool = True,
    ) -> ChatResponse:
        route = self.route_for(capability)
        if not route:
            raise NoProviderConfigured(f"No model route configured for {capability}")
        candidates = self._candidates(route)
        if exclude_providers:
            filtered = {key: value for key, value in candidates.items() if key[0] not in exclude_providers}
            # Kalau penulis satu-satunya provider yang tersedia, review tetap
            # dijalankan (tidak independen) daripada build dianggap gagal.
            candidates = filtered or candidates
        if not candidates:
            raise NoProviderConfigured(f"No configured provider available for {capability}")
        self._check_budget(project_id)
        last_error: ProviderError | None = None
        failures: list[str] = []
        for provider_id, model in candidates:
            api_key = self.get_api_key(provider_id)
            if not api_key:
                continue
            provider = self.providers[provider_id]
            # Jangan minta output lebih besar dari batas provider: sebagian API
            # membalas 400 hanya karena `max_tokens` terlalu besar.
            requested_tokens = max_tokens
            limit = getattr(provider, "max_output_tokens", None)
            if limit:
                requested_tokens = min(requested_tokens, int(limit))
            attempt = 0
            while True:
                attempt += 1
                self._check_budget(project_id)
                started = time.monotonic()
                try:
                    with self._semaphores[provider_id]:
                        self._wait_for_slot(provider_id)
                        response = provider.complete(
                            api_key, model, messages, max_tokens=requested_tokens, temperature=temperature
                        )
                    response.provider = provider_id
                    response.model = response.model or model
                    response.duration_ms = response.duration_ms or int((time.monotonic() - started) * 1000)
                    cost = response.cost or 0.0
                    self._record_usage(
                        project_id,
                        task_id,
                        provider_id,
                        response.model,
                        capability,
                        "success",
                        attempt,
                        response.duration_ms,
                        response.input_tokens,
                        response.output_tokens,
                        cost,
                    )
                    if project_id:
                        db.execute(
                            "UPDATE projects SET tokens_used = tokens_used + ?, cost_used = cost_used + ?, updated_at = ? WHERE id = ?",
                            (response.input_tokens + response.output_tokens, cost, now_iso(), project_id),
                        )
                    self._set_setting(f"provider:{provider_id}:status", "connected")
                    self._set_setting(f"provider:{provider_id}:last_error", "")
                    return response
                except ProviderError as exc:
                    last_error = exc
                    failures.append(f"{provider_id}/{model}: {exc}")
                    # Sebagian provider menolak karena batas output; coba sekali
                    # lagi dengan permintaan yang lebih kecil sebelum menyerah.
                    if not exc.retryable and exc.status_code == 400 and requested_tokens > 1024 and _looks_like_token_limit(str(exc)):
                        requested_tokens = max(1024, requested_tokens // 2)
                        failures.append(f"{provider_id}/{model}: mencoba ulang dengan max_tokens={requested_tokens}")
                        continue
                    duration_ms = int((time.monotonic() - started) * 1000)
                    self._record_usage(
                        project_id,
                        task_id,
                        provider_id,
                        model,
                        capability,
                        "error",
                        attempt,
                        duration_ms,
                        error=str(exc),
                    )
                    self._set_setting(f"provider:{provider_id}:status", "error")
                    self._set_setting(f"provider:{provider_id}:last_error", str(exc))
                    if not exc.retryable or attempt > max_retries:
                        break
                    time.sleep(min(8.0, 0.5 * (2 ** (attempt - 1))) + random.uniform(0, 0.25))
        if _auto_retry and self.refresh_auto_route(capability):
            # Model default ternyata tidak tersedia di akun ini: coba sekali
            # lagi memakai model hasil katalog provider.
            return self.complete(
                capability,
                messages,
                project_id=project_id,
                task_id=task_id,
                max_tokens=max_tokens,
                temperature=temperature,
                max_retries=max_retries,
                exclude_providers=exclude_providers,
                _auto_retry=False,
            )
        if failures:
            raise ProviderError(
                "manager",
                f"Semua provider gagal untuk {capability}: " + " | ".join(failures[:4]),
                getattr(last_error, "status_code", None),
            )
        raise last_error or NoProviderConfigured(f"No provider completed the {capability} task")


provider_manager = ProviderManager()
