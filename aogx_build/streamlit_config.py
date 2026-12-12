from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from .providers.manager import provider_manager

PROVIDER_IDS = ("groq", "openrouter", "xkiro", "gemini", "nvidia", "cohere", "tavily")
CHAT_PROVIDER_IDS = set(PROVIDER_IDS) - {"tavily"}
CAPABILITIES = {"general", "reasoning", "coding", "vision", "review", "rerank", "chat"}
DEFAULT_GROQ_CHAT_MODEL = "openai/gpt-oss-120b"
GROQ_CHAT_FALLBACK_MODEL = "openai/gpt-oss-20b"
# Nama key alternatif yang sering dipakai orang di secrets.
PROVIDER_ALIASES = {
    "openrouter": ("open_router", "open-router"),
    "gemini": ("google_gemini", "google"),
    "xkiro": ("x_kiro",),
}
# Model default per provider. Dipakai hanya untuk route otomatis; route manual
# di secrets selalu menang.
DEFAULT_MODELS = {
    "groq": DEFAULT_GROQ_CHAT_MODEL,
    "gemini": "gemini-2.5-flash",
    "openrouter": "google/gemini-2.5-flash",
    "cohere": "command-a-03-2025",
}
# Urutan provider untuk setiap kemampuan. Provider tanpa model default
# (mis. xkiro) tidak ikut otomatis karena model-nya harus dipilih manual.
AUTO_ROUTE_ORDER = {
    "chat": ("groq", "gemini", "openrouter", "cohere", "xkiro", "nvidia"),
    "general": ("groq", "gemini", "openrouter", "cohere", "xkiro", "nvidia"),
    "reasoning": ("gemini", "groq", "openrouter", "cohere", "xkiro", "nvidia"),
    "coding": ("gemini", "groq", "openrouter", "cohere", "xkiro", "nvidia"),
    "review": ("gemini", "groq", "openrouter", "cohere", "xkiro", "nvidia"),
    "vision": ("gemini", "cohere"),
}
# Kemampuan yang benar-benar dipakai pipeline build.
BUILD_CAPABILITIES = ("reasoning", "coding", "review")
RETIRED_GROQ_MODELS = {
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "qwen/qwen3-32b",
}


def _nested(value: Any, *path: str) -> Any:
    current = value
    for key in path:
        if not isinstance(current, Mapping):
            return None
        current = current.get(key)
    return current


def _first_value(secrets: Mapping[str, Any], paths: tuple[tuple[str, ...], ...]) -> Any:
    for path in paths:
        value = _nested(secrets, *path)
        if value not in (None, ""):
            return value
    return None


def _provider_secret(secrets: Mapping[str, Any], provider_id: str) -> tuple[str | None, bool]:
    prefix = provider_id.upper()
    key_paths: list[tuple[str, ...]] = [
        ("providers", provider_id, "api_key"),
        ("aogi", "providers", provider_id, "api_key"),
        (provider_id, "api_key"),
        (f"{prefix}_API_KEY",),
        (f"AOGI_{prefix}_API_KEY",),
        (f"{prefix}_KEY",),
    ]
    for alias in PROVIDER_ALIASES.get(provider_id, ()):
        alias_prefix = alias.upper()
        key_paths.extend(
            [
                ("providers", alias, "api_key"),
                (alias, "api_key"),
                (f"{alias_prefix}_API_KEY",),
                (f"AOGI_{alias_prefix}_API_KEY",),
            ]
        )
    api_key = _first_value(secrets, tuple(key_paths))
    enabled_value = _first_value(
        secrets,
        (
            ("providers", provider_id, "enabled"),
            ("aogi", "providers", provider_id, "enabled"),
            (provider_id, "enabled"),
        ),
    )
    if isinstance(enabled_value, str):
        enabled = enabled_value.strip().lower() not in {"0", "false", "no", "off"}
    else:
        enabled = bool(enabled_value) if enabled_value is not None else True
    return (str(api_key).strip() or None) if api_key is not None else None, enabled


def _model_override(secrets: Mapping[str, Any], provider_id: str) -> str | None:
    """Model bisa dipaksa lewat secrets: ``GROQ_MODEL``, ``[xkiro] model``, dll."""
    prefix = provider_id.upper()
    value = _first_value(
        secrets,
        (
            ("providers", provider_id, "model"),
            ("aogi", "providers", provider_id, "model"),
            (provider_id, "model"),
            (f"{prefix}_MODEL",),
            (f"AOGI_{prefix}_MODEL",),
        ),
    )
    return str(value).strip() if value not in (None, "") else None


def _normalize_routes(value: Any) -> dict[str, dict[str, Any]]:
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, Mapping):
        raise TypeError("routes must be a TOML table or JSON object")

    routes: dict[str, dict[str, Any]] = {}
    for capability, raw_route in value.items():
        if capability not in CAPABILITIES:
            continue
        if not isinstance(raw_route, Mapping):
            raise TypeError(f"route {capability} must be a table")
        provider = str(raw_route.get("provider") or "").strip()
        model = str(raw_route.get("model") or "").strip()
        if not provider or provider not in CHAT_PROVIDER_IDS:
            raise ValueError(f"route {capability} has an invalid provider")
        if not model:
            raise ValueError(f"route {capability} has no model")
        fallbacks: list[dict[str, str]] = []
        for raw_fallback in raw_route.get("fallbacks") or []:
            if not isinstance(raw_fallback, Mapping):
                raise TypeError(f"route {capability} fallback must be a table")
            fallback_provider = str(raw_fallback.get("provider") or "").strip()
            fallback_model = str(raw_fallback.get("model") or "").strip()
            if fallback_provider not in CHAT_PROVIDER_IDS or not fallback_model:
                raise ValueError(f"route {capability} has an invalid fallback")
            fallbacks.append({"provider": fallback_provider, "model": fallback_model})
        routes[capability] = {"provider": provider, "model": model, "fallbacks": fallbacks}
    return routes


def apply_streamlit_secrets(secrets: Mapping[str, Any]) -> dict[str, Any]:
    """Load provider credentials and routes from a Streamlit secrets mapping.

    Supported credential formats include ``[providers.gemini]``, ``[gemini]``,
    ``GEMINI_API_KEY``, and ``AOGI_GEMINI_API_KEY``. Routes can be supplied as
    ``[routes.reasoning]`` tables or as a JSON object in ``AOGI_ROUTES``.
    """

    summary: dict[str, Any] = {"providers": [], "routes": False, "errors": []}
    for provider_id in PROVIDER_IDS:
        api_key, enabled = _provider_secret(secrets, provider_id)
        if not api_key:
            continue
        try:
            if provider_manager.get_api_key(provider_id) != api_key or provider_manager.is_enabled(provider_id) != enabled:
                provider_manager.set_credentials(provider_id, api_key, enabled=enabled)
            summary["providers"].append(provider_id)
        except Exception as exc:  # noqa: BLE001 - report provider id without leaking secrets
            summary["errors"].append(f"{provider_id}: {exc}")

    raw_routes = _first_value(
        secrets,
        (
            ("routes",),
            ("aogi", "routes"),
            ("AOGI_ROUTES",),
        ),
    )
    routes = dict(provider_manager.get_routes())
    if raw_routes:
        try:
            routes.update(_normalize_routes(raw_routes))
        except Exception as exc:  # noqa: BLE001 - invalid route config must be visible
            summary["errors"].append(f"routes: {exc}")

    chat_route = routes.get("chat") or {}
    if chat_route.get("provider") == "groq" and chat_route.get("model") in RETIRED_GROQ_MODELS:
        chat_route = {
            "provider": "groq",
            "model": DEFAULT_GROQ_CHAT_MODEL,
            "fallbacks": [{"provider": "groq", "model": GROQ_CHAT_FALLBACK_MODEL}],
        }
        routes["chat"] = chat_route

    groq_models = _first_value(
        secrets,
        (
            ("providers", "groq", "model"),
            ("aogi", "providers", "groq", "model"),
            ("groq", "model"),
            ("GROQ_MODEL",),
        ),
    )

    # Route otomatis: begitu ada API key, seluruh kemampuan build (reasoning,
    # coding, review) harus langsung terpasang. Dulu hanya route "chat" yang
    # dibuat, jadi walaupun key lengkap terpasang, build tetap memakai template
    # deterministik karena "route coding/review belum dikonfigurasi".
    available = set(provider_manager.configured_providers())
    # Escape hatch: keluarkan provider tertentu dari routing otomatis, mis.
    # ROUTE_EXCLUDE = "xkiro, groq" bila gateway-nya menolak permintaan kita.
    raw_exclude = _first_value(
        secrets,
        (
            ("route_exclude",),
            ("ROUTE_EXCLUDE",),
            ("AOGI_ROUTE_EXCLUDE",),
            ("aogi", "route_exclude"),
        ),
    )
    excluded = {
        item.strip().lower()
        for item in str(raw_exclude or "").replace(",", " ").split()
        if item.strip()
    }
    available -= excluded
    for capability, order in AUTO_ROUTE_ORDER.items():
        current = routes.get(capability)
        if current and not current.get("auto"):
            continue  # route manual pengguna tidak boleh ditimpa
        models = {
            provider_id: (_model_override(secrets, provider_id) or DEFAULT_MODELS.get(provider_id))
            for provider_id in order
            if provider_id in available
        }
        chain = [provider_id for provider_id in order if models.get(provider_id)]
        if not chain:
            continue
        primary = chain[0]
        model = models[primary]
        if primary == "groq" and groq_models:
            override = str(groq_models).strip()
            model = DEFAULT_GROQ_CHAT_MODEL if override in RETIRED_GROQ_MODELS else override
        fallbacks = [{"provider": provider_id, "model": models[provider_id]} for provider_id in chain[1:]]
        if primary == "groq":
            fallbacks.insert(0, {"provider": "groq", "model": GROQ_CHAT_FALLBACK_MODEL})
        routes[capability] = {"provider": primary, "model": model, "fallbacks": fallbacks, "auto": True}

    if routes and provider_manager.get_routes() != routes:
        provider_manager.set_routes(routes)
    summary["routes"] = bool(routes)
    summary["capabilities"] = {
        capability: f"{route.get('provider')}/{route.get('model')}"
        for capability, route in routes.items()
        if route.get("provider")
    }
    summary["missing_build_routes"] = [
        capability for capability in BUILD_CAPABILITIES if capability not in routes
    ]
    return summary
