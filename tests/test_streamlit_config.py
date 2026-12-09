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
    assert provider_manager.get_routes()["chat"] == {
        "provider": "groq",
        "model": "openai/gpt-oss-120b",
        "fallbacks": [{"provider": "groq", "model": "openai/gpt-oss-20b"}],
    }


def test_retired_groq_chat_model_is_migrated():
    secrets = {
        "GROQ_API_KEY": "groq-secret",
        "AOGI_ROUTES": json.dumps(
            {"chat": {"provider": "groq", "model": "llama-3.3-70b-versatile", "fallbacks": []}}
        ),
    }

    apply_streamlit_secrets(secrets)

    assert provider_manager.get_routes()["chat"]["model"] == "openai/gpt-oss-120b"
