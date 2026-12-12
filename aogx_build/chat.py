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
# Pertanyaan yang membuka kalimat = minta penjelasan, bukan perintah build.
QUESTION_PREFIXES = (
    "bagaimana",
    "gimana",
    "cara ",
    "jelaskan",
    "jelasin",
    "apa itu",
    "apa yang",
    "apakah",
    "kenapa",
    "mengapa",
    "how to",
    "what is",
    "what's",
    "explain",
    "why",
    "tell me about",
)
# Kata pengisi: tidak dihitung sebagai "objek" yang mau dibuat.
FILLER_WORDS = {
    "kamu",
    "anda",
    "kau",
    "kalian",
    "saya",
    "aku",
    "kami",
    "kita",
    "bisa",
    "bisakah",
    "dapat",
    "dapatkah",
    "mampu",
    "boleh",
    "bolehkah",
    "bs",
    "nggak",
    "ngga",
    "enggak",
    "gak",
    "ga",
    "tidak",
    "tak",
    "kan",
    "kah",
    "apa",
    "apakah",
    "halo",
    "hai",
    "hello",
    "hi",
    "min",
    "kak",
    "mas",
    "mbak",
    "dong",
    "donk",
    "deh",
    "sih",
    "ya",
    "yah",
    "nih",
    "loh",
    "kok",
    "tolong",
    "mohon",
    "coba",
    "minta",
    "please",
    "sebuah",
    "suatu",
    "yang",
    "untuk",
    "dengan",
    "dan",
    "atau",
    "di",
    "ke",
    "dari",
    "pada",
    "dalam",
    "itu",
    "ini",
    "nya",
    "punya",
    "milik",
    "mau",
    "ingin",
    "pengen",
    "butuh",
    "perlu",
}
# Token generik = kata kerja/nama build + pengisi. Kata di luar ini dianggap
# objek spesifik ("chatbot", "kasir", "toko"), penanda perintah build sungguhan.
GENERIC_BUILD_TOKENS = (
    BUILD_VERBS
    | {noun for noun in BUILD_NOUNS if " " not in noun and "-" not in noun}
    | FILLER_WORDS
)
CAPABILITY_PATTERNS = (
    r"\b(?:kamu|anda|kau|kalian|aogx|aogi)\b[^.?!]{0,60}\b(?:bisa|dapat|mampu|bs)\b",
    r"\b(?:apakah|apa|bisakah|dapatkah|bolehkah)\b[^?]{0,80}\b(?:bisa|dapat|mampu|buat|bikin|membuat|membangun)\b",
    r"^(?:bisa|bisakah|dapat|dapatkah)\b[^?]{0,80}\b(?:buat|bikin|membuat|membangun)\b",
    r"\b(?:bisa|dapat)\s+(?:nggak|ngga|enggak|gak|ga|tidak|tak)\b",
    r"\b(?:can|could|are)\s+you\b[^?]{0,60}\b(?:build|make|create|help)\b",
)

SYSTEM_PROMPT = """
You are AOGI.Build, a helpful AI assistant. Reply naturally like a normal chat assistant in the user's language.
Be clear, friendly, and concise. You can discuss ideas, answer questions, explain concepts, and help plan work.
Do not claim that you created files, ran tests, or deployed an application unless the build system explicitly confirmed it.
When the user directly asks to create an application, website, API, dashboard, or other software project, the application will hand that request to its build workflow.
""".strip()


def _contains_word(text: str, word: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text) is not None


def is_capability_question(text: str) -> bool:
    """True untuk pertanyaan kemampuan, mis. "kamu bisa buat aplikasi nggak?"."""
    lowered = " ".join((text or "").strip().lower().split())
    if not lowered:
        return False
    return any(re.search(pattern, lowered) for pattern in CAPABILITY_PATTERNS)


def _build_subject(text: str) -> list[str]:
    """Kata objek spesifik di luar kata kerja/nama build dan kata pengisi."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [word for word in words if len(word) > 2 and word not in GENERIC_BUILD_TOKENS]


def _starts_with_question(lowered: str) -> bool:
    return any(lowered.startswith(prefix) for prefix in QUESTION_PREFIXES)


def is_build_request(text: str) -> bool:
    lowered = " ".join(text.strip().lower().split())
    if not lowered:
        return False
    first = lowered.split(maxsplit=1)[0]
    if first in TARGET_PREFIXES:
        return True  # prefix target eksplisit: /react buatkan … selalu build
    if _starts_with_question(lowered):
        return False  # "bagaimana cara membuat aplikasi?", "apa itu dashboard?"

    has_verb = any(_contains_word(lowered, verb) for verb in BUILD_VERBS)
    has_noun = any(_contains_word(lowered, noun) for noun in BUILD_NOUNS)
    desire = any(phrase in lowered for phrase in DESIRE_PHRASES)
    if not (has_verb and has_noun) and not (has_noun and desire):
        return False

    # "kamu bisa buat aplikasi nggak?" / "bisa buat aplikasi?" — pertanyaan
    # kemampuan tanpa objek spesifik: jawab sebagai chat, jangan langsung build.
    # Bila ada objek spesifik ("bisa buatkan aplikasi chatbot?") tetap build.
    if is_capability_question(lowered) and not _build_subject(lowered):
        return False
    return True


def _deterministic_reply(text: str) -> str:
    lowered = text.strip().lower()
    if any(phrase in lowered for phrase in ("halo", "hai", "hello", "hi", "pagi", "siang", "sore", "malam")):
        return "Halo! Ada yang bisa saya bantu? Kita bisa ngobrol biasa, atau kamu bisa meminta saya membuat aplikasi."
    if any(phrase in lowered for phrase in ("terima kasih", "makasih", "thanks", "thank you")):
        return "Sama-sama! Kalau ada yang perlu dibantu, tinggal bilang saja."
    if is_capability_question(lowered):
        return (
            "Bisa! Saya bisa menyiapkan aplikasi web (HTML/CSS/JS), dashboard, API, sampai proyek "
            "Streamlit atau React. Ceritakan aplikasi yang kamu inginkan — misalnya "
            "\"buatkan aplikasi absensi karyawan\" — nanti saya tanya format, stack, dan fiturnya "
            "lewat kartu dulu sebelum mulai build."
        )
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
