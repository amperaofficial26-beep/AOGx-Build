from __future__ import annotations

import time
from typing import Any

import httpx

from .base import ProviderError


class TavilyClient:
    id = "tavily"
    name = "Tavily Research"
    docs_url = "https://docs.tavily.com/documentation/api-reference/introduction"
    base_url = "https://api.tavily.com"

    def __init__(self, api_key: str, timeout: float = 60):
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _post(self, endpoint: str, payload: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        try:
            response = httpx.post(f"{self.base_url}/{endpoint}", headers=self._headers(), json=payload, timeout=timeout or self.timeout)
        except httpx.HTTPError as exc:
            raise ProviderError(self.id, f"Tavily request failed: {exc}", retryable=True) from exc
        if response.status_code >= 400:
            raise ProviderError(
                self.id,
                f"Tavily {endpoint} failed ({response.status_code}): {response.text[:800]}",
                response.status_code,
                response.status_code in {408, 429} or response.status_code >= 500,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError(self.id, "Tavily returned invalid JSON", retryable=True) from exc

    def search(self, query: str, max_results: int = 6, search_depth: str = "advanced") -> dict[str, Any]:
        return self._post(
            "search",
            {
                "query": query,
                "max_results": max_results,
                "search_depth": search_depth,
                "chunks_per_source": 3,
                "include_raw_content": False,
            },
        )

    def extract(self, urls: list[str], query: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"urls": urls, "extract_depth": "advanced", "format": "markdown"}
        if query:
            payload["query"] = query
            payload["chunks_per_source"] = 3
        return self._post("extract", payload)

    def crawl(
        self,
        url: str,
        instructions: str,
        limit: int = 12,
        max_depth: int = 2,
        max_breadth: int = 12,
    ) -> dict[str, Any]:
        return self._post(
            "crawl",
            {
                "url": url,
                "instructions": instructions,
                "limit": limit,
                "max_depth": max_depth,
                "max_breadth": max_breadth,
                "extract_depth": "advanced",
                "format": "markdown",
                "timeout": 150,
            },
            timeout=160,
        )

    def research(self, input_text: str, output_schema: dict[str, Any] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"input": input_text, "model": "mini", "stream": False}
        if output_schema:
            payload["output_schema"] = output_schema
        task = self._post("research", payload)
        request_id = task.get("request_id")
        if not request_id:
            raise ProviderError(self.id, "Tavily research response omitted request_id")
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            try:
                response = httpx.get(
                    f"{self.base_url}/research/{request_id}",
                    headers=self._headers(),
                    params={"include_usage": True},
                    timeout=30,
                )
            except httpx.HTTPError as exc:
                raise ProviderError(self.id, f"Research polling failed: {exc}", retryable=True) from exc
            if response.status_code >= 400:
                raise ProviderError(self.id, f"Research polling failed ({response.status_code})", response.status_code, response.status_code >= 500)
            result = response.json()
            if result.get("status") == "completed":
                return result
            if result.get("status") == "failed":
                raise ProviderError(self.id, f"Tavily research failed: {result.get('error') or result}")
            time.sleep(2)
        raise ProviderError(self.id, "Tavily research timed out", retryable=False)
