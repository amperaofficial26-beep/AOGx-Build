from .openai_compatible import OpenAICompatibleProvider


class XKiroProvider(OpenAICompatibleProvider):
    id = "xkiro"
    name = "xKiro"
    docs_url = "https://docs.xkiro.com/api/chat-completions/"
    base_url = "https://api.xkiro.com/v1"
    token_parameter = "max_tokens"
    max_output_tokens = 8000
