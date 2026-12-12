from __future__ import annotations

import time
from typing import Any

import httpx

from .base import BaseProvider, ChatResponse, ModelInfo, ProviderError


class CohereProvider(BaseProvider):
    id = "cohere"
    name = "Cohere"
    docs_url = "https://docs.cohere.com/reference/chat"
    base_url = "https://api.cohere.com"
    capabilities = ("general", "reasoning", "coding", "rerank")
    max_output_tokens = 4000

    def _headers(self, api_key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json", "X-Client-Name": "AOGI.Build"}

    def list_models(self, api_key: str) -> list[ModelInfo]:
        try:
            response = httpx.get(
                f"{self.base_url}/v1/models",
                headers=self._headers(api_key),
                params={"endpoint": "chat", "page_size": 100},
                timeout=30,
            )
        except httpx.HTTPError as exc:
            raise ProviderError(self.id, f"Could not reach Cohere: {exc}", retryable=True) from exc
        if response.status_code >= 400:
            raise ProviderError(
                self.id,
                f"Model listing failed ({response.status_code}): {response.text[:500]}",
                response.status_code,
                response.status_code == 429 or response.status_code >= 500,
            )
        models: list[ModelInfo] = []
        for item in response.json().get("models", []):
            name = item.get("name")
            if not name:
                continue
            features = item.get("features") or []
            capabilities = ["general", "reasoning", "coding"]
            if "vision" in features or "vision" in name:
                capabilities.append("vision")
            if "rerank" in features or "rerank" in name:
                capabilities.append("rerank")
            models.append(
                ModelInfo(
                    id=name,
                    name=name,
                    context_length=item.get("context_length"),
                    capabilities=capabilities,
                    metadata={"endpoints": item.get("endpoints"), "features": features},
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
        payload: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens, "stream": False}
        if temperature is not None:
            payload["temperature"] = temperature
        started = time.monotonic()
        try:
            response = httpx.post(f"{self.base_url}/v2/chat", headers=self._headers(api_key), json=payload, timeout=90)
        except httpx.HTTPError as exc:
            raise ProviderError(self.id, f"Request failed: {exc}", retryable=True) from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        if response.status_code >= 400:
            raise ProviderError(
                self.id,
                f"{self.name} chat gagal ({response.status_code}) di {self.base_url}: {response.text[:600]}",
                response.status_code,
                response.status_code in {408, 409, 429} or response.status_code >= 500,
            )
        try:
            data = response.json()
            content = data["message"].get("content") or []
            text = "".join(str(item.get("text", "")) for item in content if isinstance(item, dict) and item.get("type") == "text")
            usage = data.get("usage") or {}
            billed_units = usage.get("billed_units") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(self.id, "Cohere returned an invalid response shape", retryable=True) from exc
        return ChatResponse(
            text=text,
            provider=self.id,
            model=model,
            input_tokens=int(billed_units.get("input_tokens") or usage.get("input_tokens") or 0),
            output_tokens=int(billed_units.get("output_tokens") or usage.get("output_tokens") or 0),
            duration_ms=duration_ms,
            metadata={"finish_reason": data.get("finish_reason"), "raw_usage": usage},
        )
