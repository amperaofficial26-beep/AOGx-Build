from __future__ import annotations

import time
from typing import Any, ClassVar

import httpx

from .base import BaseProvider, ChatResponse, ModelInfo, ProviderError


class OpenAICompatibleProvider(BaseProvider):
    """Shared wire-format adapter for documented OpenAI-compatible providers."""

    base_url = ""
    token_parameter = "max_completion_tokens"
    # Batas output aman; sebagian model menolak permintaan di atas limitnya.
    max_output_tokens = 8000
    extra_headers: ClassVar[dict[str, str]] = {}

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            **self.extra_headers,
        }

    def list_models(self, api_key: str) -> list[ModelInfo]:
        url = f"{self.base_url}/models"
        try:
            response = httpx.get(url, headers=self._headers(api_key), timeout=30)
        except httpx.HTTPError as exc:
            raise ProviderError(self.id, f"Could not reach {self.name}: {exc}", retryable=True) from exc
        if response.status_code >= 400:
            raise ProviderError(
                self.id,
                f"Model listing failed ({response.status_code}): {response.text[:500]}",
                response.status_code,
                response.status_code == 429 or response.status_code >= 500,
            )
        payload = response.json()
        models: list[ModelInfo] = []
        for item in payload.get("data", []):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            architecture = item.get("architecture") or {}
            modalities = architecture.get("input_modalities") or architecture.get("modality") or []
            if isinstance(modalities, str):
                modalities = [part.strip() for part in modalities.split("+")]
            capabilities = ["general", "reasoning", "coding"]
            if "image" in modalities:
                capabilities.append("vision")
            models.append(
                ModelInfo(
                    id=item["id"],
                    name=item.get("name") or item.get("id"),
                    context_length=item.get("context_length") or item.get("contextWindow"),
                    capabilities=capabilities,
                    metadata={"pricing": item.get("pricing"), "owned_by": item.get("owned_by")},
                )
            )
        return models

    def complete(
        self,
        api_key: str,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 6000,
        temperature: float | None = None,
    ) -> ChatResponse:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            self.token_parameter: max_tokens,
            "stream": False,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        started = time.monotonic()
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers=self._headers(api_key),
                json=payload,
                timeout=90,
            )
        except httpx.HTTPError as exc:
            raise ProviderError(self.id, f"Request failed: {exc}", retryable=True) from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        if response.status_code >= 400:
            raise ProviderError(
                self.id,
                f"{self.name} chat gagal ({response.status_code}): {response.text[:600]}",
                response.status_code,
                response.status_code in {408, 409, 425, 429} or response.status_code >= 500,
            )
        try:
            data = response.json()
            choice = data["choices"][0]
            content = choice["message"].get("content", "")
            if isinstance(content, list):
                content = "".join(
                    part.get("text", "") for part in content if isinstance(part, dict) and part.get("type") in {None, "text", "output_text"}
                )
            usage = data.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(self.id, "Provider returned an invalid response shape", retryable=True) from exc
        cost = usage.get("cost")
        if cost is None and isinstance(usage.get("cost_details"), dict):
            cost = usage["cost_details"].get("total_cost")
        return ChatResponse(
            text=str(content),
            provider=self.id,
            model=str(data.get("model") or model),
            input_tokens=int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
            cost=float(cost) if cost is not None else None,
            duration_ms=duration_ms,
            metadata={"finish_reason": choice.get("finish_reason"), "raw_usage": usage},
        )
