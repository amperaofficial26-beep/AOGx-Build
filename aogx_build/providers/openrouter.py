from typing import ClassVar

from .openai_compatible import OpenAICompatibleProvider


class OpenRouterProvider(OpenAICompatibleProvider):
    id = "openrouter"
    name = "OpenRouter"
    docs_url = "https://openrouter.ai/docs/api/api-reference/chat/send-chat-completion-request"
    base_url = "https://openrouter.ai/api/v1"
    token_parameter = "max_completion_tokens"
    max_output_tokens = 16000
    extra_headers: ClassVar[dict[str, str]] = {"X-OpenRouter-Title": "AOGI.Build"}
