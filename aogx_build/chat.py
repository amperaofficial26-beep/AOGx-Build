from __future__ import annotations

import re
from typing import Any

from .providers.base import ChatResponse, NoProviderConfigured, ProviderError
from .providers.manager import provider_manager

BUILD_VERBS = {
    "buat",
    "buatkan",
    "buatlah",
    "bikin",
    "bikinkan",
    "create",
    "build",
    "develop",
    "implement",
    "implementasikan",
    "generate",
    "code",
    "kerjakan",
    "make",
}
BUILD_NOUNS = {
    "aplikasi",
    "app",
    "application",
    "website",
    "situs",
    "web",
    "dashboard",
    "api",
    "backend",
    "frontend",
    "sistem",
    "system",
    "program",
    "script",
    "tool",
    "alat",
    "landing page",
    "e-commerce",
    "ecommerce",
    "toko online",
    "chatbot",
    "bot",
    "game",
    "mobile",
    "android",
    "ios",
    "desktop",
    "library",
    "package",
    "fungsi",
    "function",
}
DESIRE_PHRASES = (
    "saya mau",
    "saya ingin",
    "aku mau",
    "aku ingin",
    "i want",
    "i need",
    "i'd like",
    "i would like",
)
TARGET_PREFIXES = {"/web", "/html", "/streamlit", "/streamlit+github", "/flask", "/fastapi", "/react", "/nextjs"}
QUESTION_PHRASES = (
    "bagaimana cara",
    "cara membuat",
    "cara buat",
    "how to",
    "apa itu",
    "what is",
    "jelaskan",
    "explain",
    "mengapa",
    "kenapa",
    "why",
)

SYSTEM_PROMPT = """
You are AOGI.Build, a helpful AI assistant. Reply naturally like a normal chat assistant in the user's language.
Be clear, friendly, and concise. You can discuss ideas, answer questions, explain concepts, and help plan work.
Do not claim that you created files, ran tests, or deployed an application unless the build system explicitly confirmed it.
When the user directly asks to create an application, website, API, dashboard, or other software project, the application will hand that request to its build workflow.
""".strip()


def _contains_word(text: str, word: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def is_build_request(text: str) -> bool:
    lowered = text.strip().lower()
    if not lowered:
        return False
    first = lowered.split(maxsplit=1)[0]
    if first in TARGET_PREFIXES:
        return True

    has_verb = any(_contains_word(lowered, verb) for verb in BUILD_VERBS)
    has_noun = any(_contains_word(lowered, noun) for noun in BUILD_NOUNS)
    if has_verb and has_noun:
        return True

    if any(phrase in lowered for phrase in QUESTION_PHRASES):
        return False
    return has_noun and any(phrase in lowered for phrase in DESIRE_PHRASES)


def _deterministic_reply(text: str) -> str:
    lowered = text.strip().lower()
    if any(phrase in lowered for phrase in ("halo", "hai", "hello", "hi", "pagi", "siang", "sore", "malam")):
        return "Halo! Ada yang bisa saya bantu? Kita bisa ngobrol biasa, atau kamu bisa meminta saya membuat aplikasi."
    if any(phrase in lowered for phrase in ("terima kasih", "makasih", "thanks", "thank you")):
        return "Sama-sama! Kalau ada yang perlu dibantu, tinggal bilang saja."
    if any(phrase in lowered for phrase in ("bisa apa", "help", "bantuan", "capabilities")):
        return (
            "Saya bisa mengobrol dan membantu menyiapkan aplikasi. Coba tulis instruksi seperti "
            "`buatkan dashboard keuangan` atau `/streamlit buatkan aplikasi tabungan`."
        )
    return (
        "Saya belum memiliki provider AI untuk chat bebas, jadi masih memakai mode deterministic. "
        "Kamu tetap bisa meminta saya membuat aplikasi, dan saya akan menjalankan workflow build."
    )


def generate_chat_reply(messages: list[dict[str, Any]]) -> str:
    history = [
        {"role": str(item.get("role") or "user"), "content": str(item.get("content") or "")}
        for item in messages[-20:]
        if item.get("role") in {"user", "assistant"} and item.get("content")
    ]
    if not history:
        return _deterministic_reply("")
    try:
        response: ChatResponse = provider_manager.complete(
            "chat",
            [{"role": "system", "content": SYSTEM_PROMPT}, *history],
            max_tokens=3000,
            temperature=0.7,
        )
        return response.text.strip() or _deterministic_reply(history[-1]["content"])
    except NoProviderConfigured:
        return _deterministic_reply(history[-1]["content"])
    except ProviderError as exc:
        return f"Maaf, provider AI sedang tidak dapat menjawab: {exc}"
