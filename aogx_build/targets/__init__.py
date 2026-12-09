from .base import TargetAdapter
from .javascript_targets import NextjsAdapter, ReactAdapter
from .python_targets import FastAPIAdapter, FlaskAdapter, StreamlitAdapter
from .static_web import StaticWebAdapter


def get_target(target_id: str) -> TargetAdapter:
    adapters: dict[str, TargetAdapter] = {
        adapter.id: adapter
        for adapter in (
            StaticWebAdapter(),
            StreamlitAdapter(),
            ReactAdapter(),
            NextjsAdapter(),
            FlaskAdapter(),
            FastAPIAdapter(),
        )
    }
    if target_id not in adapters:
        raise ValueError(f"Unsupported target: {target_id}")
    return adapters[target_id]


def list_targets() -> list[dict[str, str]]:
    return [
        {
            "id": adapter.id,
            "name": adapter.name,
            "framework": adapter.default_framework,
            "description": adapter.description,
        }
        for adapter in (
            StaticWebAdapter(),
            StreamlitAdapter(),
            ReactAdapter(),
            NextjsAdapter(),
            FlaskAdapter(),
            FastAPIAdapter(),
        )
    ]


__all__ = ["TargetAdapter", "get_target", "list_targets"]
