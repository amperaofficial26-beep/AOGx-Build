from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TargetAdapter:
    id: str
    name: str
    default_framework: str
    description: str
    install_commands: list[list[str]] = field(default_factory=list)
    test_commands: list[list[str]] = field(default_factory=list)
    build_commands: list[list[str]] = field(default_factory=list)
    run_command: list[str] = field(default_factory=list)
    owned_paths: list[str] = field(default_factory=list)

    def architecture(self, specification: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def generate(self, workdir: Path, specification: dict[str, Any], architecture: dict[str, Any]) -> list[str]:
        raise NotImplementedError

    def server_command(self, port: int) -> list[str]:
        return [part.replace("{port}", str(port)) for part in self.run_command]

    def acceptance_checks(self, specification: dict[str, Any]) -> list[dict[str, str]]:
        features = specification.get("features") or []
        checks = [
            {"id": "AC-001", "description": "Application entry point and structure are complete for manual verification", "kind": "manual"},
            {"id": "AC-002", "description": "Required project files and documentation exist", "kind": "files"},
        ]
        for index, feature in enumerate(features, start=3):
            checks.append(
                {
                    "id": f"AC-{index:03d}",
                    "description": f"Feature is implemented and covered by a real check: {feature}",
                    "kind": "feature",
                }
            )
        return checks
