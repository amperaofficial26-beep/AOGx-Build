from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModelInfo:
    id: str
    name: str | None = None
    context_length: int | None = None
    capabilities: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name or self.id,
            "context_length": self.context_length,
            "capabilities": self.capabilities,
            "metadata": self.metadata,
        }


@dataclass
class ChatResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = None
    duration_ms: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


class ProviderError(RuntimeError):
    def __init__(self, provider: str, message: str, status_code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.retryable = retryable


class NoProviderConfigured(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


class BaseProvider:
    id: str
    name: str
    docs_url: str
    capabilities: tuple[str, ...] = ("general", "reasoning", "coding")

    def list_models(self, api_key: str) -> list[ModelInfo]:
        raise NotImplementedError

    def complete(
        self,
        api_key: str,
        model: str,
        messages: list[dict[str, Any]],
        max_tokens: int = 6000,
        temperature: float | None = None,
    ) -> ChatResponse:
        raise NotImplementedError
