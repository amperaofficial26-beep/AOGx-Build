from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .db import db
from .utils import json_dumps, now_iso


class EventBus:
    def emitter(self, project_id: str, task_id: str | None = None, run_id: int | None = None) -> Callable[..., None]:
        def emit(type: str, message: str, agent: str | None = None, level: str = "info", data: dict[str, Any] | None = None) -> int:
            with db.connect() as connection:
                cursor = connection.execute(
                    "INSERT INTO events(project_id, task_id, run_id, type, agent, level, message, data_json, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (project_id, task_id, run_id, type, agent, level, message, json_dumps(data or {}), now_iso()),
                )
                return int(cursor.lastrowid)

        return emit


event_bus = EventBus()


def get_events(project_id: str, after_id: int = 0, limit: int = 200) -> list[dict[str, Any]]:
    rows = db.fetch_all(
        "SELECT * FROM events WHERE project_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
        (project_id, after_id, limit),
    )
    return [dict(row) for row in rows]
