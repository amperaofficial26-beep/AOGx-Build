from __future__ import annotations

import pytest

from aogx_build.db import db
from aogx_build.providers.base import ChatResponse, ModelInfo, ProviderError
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


def test_writer_provider_is_still_reviewed_when_it_is_the_only_one(client, monkeypatch):
    """Satu provider tidak boleh mematikan review (build jadi needs_attention)."""
    provider_manager.set_credentials("gemini", "sk-gemini-test-1234567890")
    provider_manager.set_routes({"review": {"provider": "gemini", "model": "gemini-2.5-flash", "fallbacks": []}})
    monkeypatch.setattr(
        provider_manager.providers["gemini"],
        "complete",
        lambda *args, **kwargs: ChatResponse(text='{"findings": []}', provider="gemini", model="gemini-2.5-flash"),
    )

    response = provider_manager.complete(
        "review",
        [{"role": "user", "content": "review this"}],
        max_retries=0,
        exclude_providers={"gemini"},
    )

    assert response.text == '{"findings": []}'


def test_stale_auto_route_model_is_replaced_from_catalog(client, monkeypatch):
    """Nama model bisa dipensiunkan: route otomatis harus mencari penggantinya."""
    provider_manager.set_credentials("gemini", "sk-gemini-test-1234567890")
    provider_manager.set_routes(
        {"coding": {"provider": "gemini", "model": "model-yang-dipensiunkan", "fallbacks": [], "auto": True}}
    )
    attempts: list[str] = []

    def complete(api_key, model, messages, max_tokens=6000, temperature=None):  # noqa: ANN001
        attempts.append(model)
        if model != "gemini-2.5-flash":
            raise ProviderError("gemini", "model not found", status_code=404, retryable=False)
        return ChatResponse(text="ok", provider="gemini", model=model)

    monkeypatch.setattr(provider_manager.providers["gemini"], "complete", complete)
    monkeypatch.setattr(
        provider_manager.providers["gemini"],
        "list_models",
        lambda api_key: [ModelInfo(id="gemini-2.5-flash"), ModelInfo(id="text-embedding-004")],
    )

    response = provider_manager.complete("coding", [{"role": "user", "content": "hi"}], max_retries=0)

    assert response.text == "ok"
    assert attempts == ["model-yang-dipensiunkan", "gemini-2.5-flash"]
    assert provider_manager.get_routes()["coding"]["model"] == "gemini-2.5-flash"


def test_max_tokens_is_clamped_to_provider_limit(client, monkeypatch):
    """Permintaan 16k token ditolak Groq; batas per provider harus dipakai."""
    provider_manager.set_credentials("groq", "sk-groq-test-1234567890")
    provider_manager.set_routes(
        {"coding": {"provider": "groq", "model": "openai/gpt-oss-120b", "fallbacks": []}}
    )
    seen: dict[str, int] = {}

    def complete(api_key, model, messages, max_tokens=6000, temperature=None):  # noqa: ANN001
        seen["max_tokens"] = max_tokens
        return ChatResponse(text="ok", provider="groq", model=model)

    monkeypatch.setattr(provider_manager.providers["groq"], "complete", complete)

    provider_manager.complete("coding", [{"role": "user", "content": "hi"}], max_tokens=16000, max_retries=0)

    assert seen["max_tokens"] == provider_manager.providers["groq"].max_output_tokens == 7000


def test_token_limit_rejection_retries_with_smaller_request(client, monkeypatch):
    provider_manager.set_credentials("gemini", "sk-gemini-test-1234567890")
    provider_manager.set_routes(
        {"coding": {"provider": "gemini", "model": "gemini-2.5-flash", "fallbacks": []}}
    )
    attempts: list[int] = []

    def complete(api_key, model, messages, max_tokens=6000, temperature=None):  # noqa: ANN001
        attempts.append(max_tokens)
        if max_tokens > 4096:
            raise ProviderError(
                "gemini",
                "Gemini gagal membuat konten (400): maximum output length for this model",
                status_code=400,
            )
        return ChatResponse(text="ok", provider="gemini", model=model)

    monkeypatch.setattr(provider_manager.providers["gemini"], "complete", complete)

    response = provider_manager.complete("coding", [{"role": "user", "content": "hi"}], max_tokens=8192, max_retries=0)

    assert response.text == "ok"
    assert attempts == [8192, 4096]


def test_all_failed_providers_are_reported_together(client, monkeypatch):
    provider_manager.set_credentials("groq", "sk-groq-test-1234567890")
    provider_manager.set_credentials("cohere", "sk-cohere-test-1234567890")
    provider_manager.set_routes(
        {
            "coding": {
                "provider": "groq",
                "model": "openai/gpt-oss-120b",
                "fallbacks": [{"provider": "cohere", "model": "command-a-03-2025"}],
            }
        }
    )
    monkeypatch.setattr(
        provider_manager.providers["groq"],
        "complete",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            ProviderError("groq", "Groq chat gagal (400): model tidak mendukung json_object", status_code=400)
        ),
    )
    monkeypatch.setattr(
        provider_manager.providers["cohere"],
        "complete",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            ProviderError("cohere", "Cohere chat gagal (400): bad request", status_code=400)
        ),
    )

    with pytest.raises(ProviderError) as excinfo:
        provider_manager.complete("coding", [{"role": "user", "content": "hi"}], max_retries=0)

    message = str(excinfo.value)
    assert "Semua provider gagal untuk coding" in message
    assert "groq/openai/gpt-oss-120b" in message and "cohere/command-a-03-2025" in message
