from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..providers.manager import ProviderManager
from ..sandbox.runner import SandboxManager


@dataclass
class AgentContext:
    project: dict[str, Any]
    task: dict[str, Any]
    workdir: Path
    providers: ProviderManager
    sandbox: SandboxManager
    emit: Callable[..., int]
    specification: dict[str, Any] = field(default_factory=dict)
    architecture: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def project_id(self) -> str:
        return self.project["id"]

    @property
    def task_id(self) -> str:
        return self.task["id"]

    def event(self, type: str, message: str, level: str = "info", data: dict[str, Any] | None = None) -> int:
        return self.emit(type, message, agent=self.task["agent"], level=level, data=data)


class BaseAgent:
    role = "agent"

    def run(self, context: AgentContext) -> dict[str, Any]:
        raise NotImplementedError
