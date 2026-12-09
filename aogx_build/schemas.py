from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TargetType = Literal["streamlit-github", "static-web", "react", "nextjs", "flask", "fastapi"]


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=120)
    instruction: str = Field(min_length=10, max_length=30000)
    target: TargetType = "static-web"
    framework: str | None = Field(default=None, max_length=80)
    requirements: list[str] = Field(default_factory=list, max_length=100)
    max_iterations: int = Field(default=3, ge=1, le=10)
    token_budget: int = Field(default=120000, ge=1000, le=5000000)
    monetary_budget: float = Field(default=10.0, ge=0, le=10000)
    max_duration_seconds: int = Field(default=1800, ge=60, le=14400)
    auto_start: bool = True


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str | None = Field(default=None, max_length=10000)
    enabled: bool = True
    clear_key: bool = False


class RouteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    routes: dict[str, dict[str, Any]]

    @field_validator("routes")
    @classmethod
    def validate_routes(cls, value: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        allowed = {"general", "reasoning", "coding", "vision", "review", "rerank", "chat"}
        for capability, route in value.items():
            if capability not in allowed:
                raise ValueError(f"Unsupported capability: {capability}")
            if not route.get("provider") or not route.get("model"):
                raise ValueError("Each route requires provider and model")
            fallbacks = route.get("fallbacks", [])
            if not isinstance(fallbacks, list):
                raise ValueError("fallbacks must be a list")  # noqa: TRY004 - Pydantic validation requires ValueError
            for fallback in fallbacks:
                if not isinstance(fallback, dict) or not fallback.get("provider") or not fallback.get("model"):
                    raise ValueError("Each fallback requires provider and model")
        return value


class ControlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=1000)


class TavilyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str | None = Field(default=None, max_length=2000)
    urls: list[str] = Field(default_factory=list, max_length=20)
    url: str | None = Field(default=None, max_length=2000)
    instructions: str | None = Field(default=None, max_length=2000)
    input: str | None = Field(default=None, max_length=10000)
    project_id: str | None = None


class ProjectView(BaseModel):
    id: str
    name: str
    instruction: str
    target: str
    framework: str | None
    status: str
    phase: str
    progress: int
    mode: str
    iteration: int
    max_iterations: int
    tokens_used: int
    cost_used: float
    error: str | None
    created_at: str
    updated_at: str
    started_at: str | None
    completed_at: str | None
    quality_gate: dict[str, Any] | None = None
    specification: dict[str, Any] | None = None
    architecture: dict[str, Any] | None = None


class ProviderView(BaseModel):
    id: str
    name: str
    docs_url: str
    configured: bool
    enabled: bool
    key_hint: str
    capabilities: list[str]
    status: str
    last_error: str | None
    models: list[dict[str, Any]] = Field(default_factory=list)


class HealthView(BaseModel):
    status: str
    version: str
    sandbox_backend: str
    timestamp: datetime
