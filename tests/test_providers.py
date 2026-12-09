from __future__ import annotations

from aogx_build.db import db
from aogx_build.providers.base import ChatResponse, ProviderError
from aogx_build.providers.manager import provider_manager


def test_credentials_are_encrypted_and_not_returned(client):
    secret = "sk-test-1234567890abcdefghij"
    response = client.put("/api/providers/groq", json={"api_key": secret, "enabled": True})
    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is True
    assert secret not in response.text
    row = db.fetch_one("SELECT value_encrypted FROM settings WHERE key = ?", ("provider:groq:api_key",))
    assert row["value_encrypted"] != secret
    assert secret not in row["value_encrypted"]


def test_provider_fallback_and_usage(client, monkeypatch):
    provider_manager.set_credentials("groq", "sk-groq-test-1234567890")
    provider_manager.set_credentials("openrouter", "sk-openrouter-test-1234567890")
    provider_manager.set_routes(
        {"coding": {"provider": "groq", "model": "groq-test-model", "fallbacks": [{"provider": "openrouter", "model": "openrouter/test-model"}]}}
    )

    def fail(*args, **kwargs):
        raise ProviderError("groq", "rate limited", status_code=429, retryable=False)

    def succeed(*args, **kwargs):
        return ChatResponse(text="ok", provider="openrouter", model="openrouter/test-model", input_tokens=10, output_tokens=5, cost=0.001, duration_ms=12)

    monkeypatch.setattr(provider_manager.providers["groq"], "complete", fail)
    monkeypatch.setattr(provider_manager.providers["openrouter"], "complete", succeed)
    response = provider_manager.complete("coding", [{"role": "user", "content": "test"}], max_retries=0)
    assert response.provider == "openrouter"
    assert response.text == "ok"
    rows = db.fetch_all("SELECT * FROM provider_usage ORDER BY created_at")
    assert len(rows) == 2
    assert rows[0]["status"] == "error"
    assert rows[1]["status"] == "success"
    assert rows[1]["input_tokens"] == 10
