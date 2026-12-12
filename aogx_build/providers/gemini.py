from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote

import httpx

from .base import BaseProvider, ChatResponse, ModelInfo, ProviderError


class GeminiProvider(BaseProvider):
    id = "gemini"
    name = "Google Gemini"
    docs_url = "https://ai.google.dev/api/generate-content"
    base_url = "https://generativelanguage.googleapis.com/v1beta"
    capabilities = ("general", "reasoning", "coding", "vision")
    max_output_tokens = 8192

    def _headers(self, api_key: str) -> dict[str, str]:
        return {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    def list_models(self, api_key: str) -> list[ModelInfo]:
        try:
            response = httpx.get(f"{self.base_url}/models", headers=self._headers(api_key), timeout=30)
        except httpx.HTTPError as exc:
            raise ProviderError(self.id, f"Could not reach Gemini: {exc}", retryable=True) from exc
        if response.status_code >= 400:
            raise ProviderError(
                self.id,
                f"Model listing failed ({response.status_code}): {response.text[:500]}",
                response.status_code,
                response.status_code == 429 or response.status_code >= 500,
            )
        models: list[ModelInfo] = []
        for item in response.json().get("models", []):
            methods = item.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            model_id = str(item.get("name", "")).removeprefix("models/")
            if not model_id:
                continue
            models.append(
                ModelInfo(
                    id=model_id,
                    name=item.get("displayName") or model_id,
                    context_length=item.get("inputTokenLimit"),
                    capabilities=["general", "reasoning", "coding", "vision"],
                    metadata={"output_token_limit": item.get("outputTokenLimit")},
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
        contents: list[dict[str, Any]] = []
        system_parts: list[dict[str, str]] = []
        for message in messages:
            role = message.get("role", "user")
            content = message.get("content", "")
            if role == "system":
                system_parts.append({"text": str(content)})
                continue
            parts = []
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text":
                        parts.append({"text": str(part.get("text", ""))})
                    elif isinstance(part, dict) and part.get("type") == "image_url":
                        image_url = part.get("image_url", {}).get("url", "")
                        if image_url.startswith("data:"):
                            header, data = image_url.split(",", 1)
                            parts.append({"inlineData": {"mimeType": header[5:].split(";")[0], "data": data}})
            else:
                parts.append({"text": str(content)})
            contents.append({"role": "model" if role == "assistant" else "user", "parts": parts})
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}
        if temperature is not None:
            payload["generationConfig"]["temperature"] = temperature
        model_resource = model if model.startswith("models/") else f"models/{model}"
        url = f"{self.base_url}/{quote(model_resource, safe='/')}:generateContent"
        started = time.monotonic()
        try:
            response = httpx.post(url, headers=self._headers(api_key), json=payload, timeout=90)
        except httpx.HTTPError as exc:
            raise ProviderError(self.id, f"Request failed: {exc}", retryable=True) from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        if response.status_code >= 400:
            raise ProviderError(
                self.id,
                f"{self.name} gagal membuat konten ({response.status_code}): {response.text[:600]}",
                response.status_code,
                response.status_code in {408, 429} or response.status_code >= 500,
            )
        try:
            data = response.json()
            candidate = data["candidates"][0]
            text = "".join(part.get("text", "") for part in candidate.get("content", {}).get("parts", []) if "text" in part)
            usage = data.get("usageMetadata") or {}
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(self.id, "Gemini returned an invalid response shape", retryable=True) from exc
        return ChatResponse(
            text=text,
            provider=self.id,
            model=model.removeprefix("models/"),
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int(usage.get("candidatesTokenCount") or 0),
            duration_ms=duration_ms,
            metadata={"finish_reason": candidate.get("finishReason"), "raw_usage": usage},
        )
