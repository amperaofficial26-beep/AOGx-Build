from __future__ import annotations

import json

from aogx_build.providers.manager import provider_manager
from aogx_build.streamlit_config import apply_streamlit_secrets


def test_nested_streamlit_secrets_configure_provider_and_routes():
    secrets = {
        "providers": {"gemini": {"api_key": "gemini-secret"}},
        "routes": {
            "reasoning": {"provider": "gemini", "model": "gemini-2.0-flash"},
            "coding": {
                "provider": "gemini",
                "model": "gemini-2.0-flash",
                "fallbacks": [{"provider": "groq", "model": "groq-model"}],
            },
        },
    }

    summary = apply_streamlit_secrets(secrets)

    assert summary["providers"] == ["gemini"]
    assert summary["routes"] is True
    assert summary["errors"] == []
    assert provider_manager.get_api_key("gemini") == "gemini-secret"
    assert provider_manager.get_routes()["coding"]["fallbacks"][0]["provider"] == "groq"


def test_flat_streamlit_secrets_are_supported():
    routes = {"general": {"provider": "nvidia", "model": "nvidia-model", "fallbacks": []}}
    secrets = {
        "NVIDIA_API_KEY": "nvidia-secret",
        "AOGI_ROUTES": json.dumps(routes),
    }

    summary = apply_streamlit_secrets(secrets)

    assert summary["providers"] == ["nvidia"]
    assert summary["routes"] is True
    assert provider_manager.get_api_key("nvidia") == "nvidia-secret"
    assert provider_manager.get_routes()["general"]["model"] == "nvidia-model"


def test_groq_chat_route_is_configured_automatically():
    summary = apply_streamlit_secrets({"GROQ_API_KEY": "groq-secret"})

    assert summary["providers"] == ["groq"]
    route = provider_manager.get_routes()["chat"]
    assert route["provider"] == "groq"
    assert route["model"] == "openai/gpt-oss-120b"
    assert route["fallbacks"] == [{"provider": "groq", "model": "openai/gpt-oss-20b"}]
    assert route["auto"] is True


def test_retired_groq_chat_model_is_migrated():
    secrets = {
        "GROQ_API_KEY": "groq-secret",
        "AOGI_ROUTES": json.dumps(
            {"chat": {"provider": "groq", "model": "llama-3.3-70b-versatile", "fallbacks": []}}
        ),
    }

    apply_streamlit_secrets(secrets)

    assert provider_manager.get_routes()["chat"]["model"] == "openai/gpt-oss-120b"


def test_api_keys_alone_configure_every_build_route():
    """Key di secrets harus langsung mengaktifkan build AI, bukan cuma chat.

    Bug: dulu hanya route "chat" yang dibuat otomatis, jadi walaupun key
    Gemini/Groq/OpenRouter terpasang, reviewer melaporkan "route review belum
    dikonfigurasi" dan developer memakai template deterministik.
    """
    summary = apply_streamlit_secrets({"GEMINI_API_KEY": "gemini-secret"})

    routes = provider_manager.get_routes()
    for capability in ("reasoning", "coding", "review"):
        assert routes[capability]["provider"] == "gemini"
        assert routes[capability]["model"] == "gemini-2.5-flash"
        assert routes[capability]["auto"] is True
    assert summary["missing_build_routes"] == []
    assert summary["capabilities"]["coding"] == "gemini/gemini-2.5-flash"


def test_auto_routes_add_fallbacks_between_providers():
    summary = apply_streamlit_secrets(
        {
            "GEMINI_API_KEY": "gemini-secret",
            "GROQ_API_KEY": "groq-secret",
            "OPENROUTER_API_KEY": "openrouter-secret",
            "COHERE_API_KEY": "cohere-secret",
        }
    )

    assert set(summary["providers"]) == {"gemini", "groq", "openrouter", "cohere"}
    coding = provider_manager.get_routes()["coding"]
    assert coding["provider"] == "gemini"
    assert [item["provider"] for item in coding["fallbacks"]] == ["groq", "openrouter", "cohere"]
    # Chat tetap memprioritaskan Groq (paling cepat) dengan fallback lain.
    assert provider_manager.get_routes()["chat"]["provider"] == "groq"


def test_manual_routes_are_never_overwritten_by_auto_routes():
    secrets = {
        "GEMINI_API_KEY": "gemini-secret",
        "routes": {"coding": {"provider": "gemini", "model": "gemini-2.5-pro"}},
    }

    apply_streamlit_secrets(secrets)

    coding = provider_manager.get_routes()["coding"]
    assert coding["model"] == "gemini-2.5-pro"
    assert "auto" not in coding


def test_secret_key_aliases_are_recognised():
    summary = apply_streamlit_secrets({"OPEN_ROUTER_API_KEY": "openrouter-secret"})

    assert summary["providers"] == ["openrouter"]
    assert provider_manager.get_api_key("openrouter") == "openrouter-secret"


def test_tavily_key_enables_research():
    summary = apply_streamlit_secrets({"TAVILY_API_KEY": "tavily-secret"})

    assert "tavily" in summary["providers"]
    assert provider_manager.get_tavily() is not None


def test_route_exclude_removes_provider_from_auto_routes():
    summary = apply_streamlit_secrets(
        {
            "GEMINI_API_KEY": "gemini-secret",
            "GROQ_API_KEY": "groq-secret",
            "ROUTE_EXCLUDE": "gemini",
        }
    )

    assert "gemini" in summary["providers"]  # key tetap tersimpan
    coding = provider_manager.get_routes()["coding"]
    assert coding["provider"] == "groq"
    assert all(item["provider"] != "gemini" for item in coding["fallbacks"])
