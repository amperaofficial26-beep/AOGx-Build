from .base import ProviderError
from .openai_compatible import OpenAICompatibleProvider


class NvidiaProvider(OpenAICompatibleProvider):
    id = "nvidia"
    name = "NVIDIA NIM"
    docs_url = "https://docs.api.nvidia.com/nim/reference/llm-apis"
    base_url = "https://integrate.api.nvidia.com/v1"
    token_parameter = "max_tokens"
    max_output_tokens = 8000

    def list_models(self, api_key: str):
        # NVIDIA documents per-model API pages but not a verified generic
        # OpenAI-compatible /models catalog for the hosted integration API.
        # Model IDs must be selected from the official build.nvidia.com page.
        raise ProviderError(
            self.id,
            "NVIDIA NIM tidak menyediakan katalog /models generik yang terverifikasi. Pilih model ID dari halaman resmi build.nvidia.com dan masukkan manual pada routing.",
            retryable=False,
        )
