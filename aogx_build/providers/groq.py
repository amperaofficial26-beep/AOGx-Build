from .openai_compatible import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    id = "groq"
    name = "Groq"
    docs_url = "https://console.groq.com/docs/api-reference"
    base_url = "https://api.groq.com/openai/v1"
    token_parameter = "max_completion_tokens"
    max_output_tokens = 7000
