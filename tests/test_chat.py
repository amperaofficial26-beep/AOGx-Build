from __future__ import annotations

from aogx_build import chat
from aogx_build.providers.base import ChatResponse, NoProviderConfigured


def test_detects_direct_build_requests():
    assert chat.is_build_request("Buatkan dashboard keuangan dengan SQLite")
    assert chat.is_build_request("Tolong buat aplikasi tabungan")
    assert chat.is_build_request("/streamlit Buatkan aplikasi catatan")
    assert chat.is_build_request("I want to build a website for my company")


def test_does_not_treat_normal_chat_as_build_request():
    assert not chat.is_build_request("Halo, apa kabar?")
    assert not chat.is_build_request("Bagaimana cara membuat aplikasi?")
    assert not chat.is_build_request("Apa itu dashboard?")
    assert not chat.is_build_request("Buatkan cerita pendek")


def test_capability_question_is_chat_not_build():
    """Bug: "kamu bisa buat aplikasi nggak?" langsung memicu build.

    Pertanyaan kemampuan tanpa objek spesifik harus dijawab sebagai chat; dulu
    kata kerja "buat" + kata "aplikasi" sudah cukup untuk memicu build, jadi
    aplikasi langsung dibuat dengan nama dari sisa kalimat ("Nggak").
    """
    for text in (
        "kamu bisa buat aplikasi nggak",
        "kamu bisa buat aplikasi nggak?",
        "bisa buat aplikasi?",
        "apakah kamu bisa membuat aplikasi?",
        "kamu bisa apa saja",
    ):
        assert chat.is_capability_question(text), text
        assert not chat.is_build_request(text), text

    # Permintaan dengan objek spesifik tetap dianggap build.
    for text in (
        "bisa buatkan aplikasi chatbot?",
        "bisa nggak bikin landing page?",
        "buatkan saya aplikasi chatbot",
        "/react buatkan aplikasi kasir",
    ):
        assert chat.is_build_request(text), text


def test_capability_question_reply_offers_help(monkeypatch):
    class MissingProviderManager:
        def complete(self, capability, messages, **kwargs):
            raise NoProviderConfigured("missing")

    monkeypatch.setattr(chat, "provider_manager", MissingProviderManager())
    reply = chat.generate_chat_reply([{"role": "user", "content": "kamu bisa buat aplikasi nggak?"}])
    assert "Bisa!" in reply
    assert "buatkan aplikasi" in reply


def test_generate_chat_reply_uses_chat_provider(monkeypatch):
    class FakeProviderManager:
        def complete(self, capability, messages, **kwargs):
            assert capability == "chat"
            assert messages[0]["role"] == "system"
            assert messages[-1]["content"] == "Halo"
            return ChatResponse(text="Halo! Ada yang bisa saya bantu?", provider="fake", model="fake-model")

    monkeypatch.setattr(chat, "provider_manager", FakeProviderManager())
    reply = chat.generate_chat_reply([{"role": "user", "content": "Halo"}])
    assert reply == "Halo! Ada yang bisa saya bantu?"


def test_generate_chat_reply_has_deterministic_fallback(monkeypatch):
    class MissingProviderManager:
        def complete(self, capability, messages, **kwargs):
            raise NoProviderConfigured("missing")

    monkeypatch.setattr(chat, "provider_manager", MissingProviderManager())
    reply = chat.generate_chat_reply([{"role": "user", "content": "Halo"}])
    assert "Halo!" in reply
