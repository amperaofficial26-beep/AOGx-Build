from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .config import settings
from .utils import json_dumps, now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    instruction TEXT NOT NULL,
    target TEXT NOT NULL,
    framework TEXT,
    requirements_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'draft',
    phase TEXT NOT NULL DEFAULT 'intake',
    progress INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'undetermined',
    spec_json TEXT,
    architecture_json TEXT,
    acceptance_json TEXT,
    quality_gate_json TEXT,
    run_id INTEGER NOT NULL DEFAULT 0,
    iteration INTEGER NOT NULL DEFAULT 0,
    max_iterations INTEGER NOT NULL DEFAULT 3,
    token_budget INTEGER NOT NULL DEFAULT 120000,
    monetary_budget REAL NOT NULL DEFAULT 10,
    max_duration_seconds INTEGER NOT NULL DEFAULT 1800,
    tokens_used INTEGER NOT NULL DEFAULT 0,
    cost_used REAL NOT NULL DEFAULT 0,
    pause_requested INTEGER NOT NULL DEFAULT 0,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    stop_requested INTEGER NOT NULL DEFAULT 0,
    checkpoint_json TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    run_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    agent TEXT NOT NULL,
    capability TEXT NOT NULL DEFAULT 'general',
    provider TEXT,
    model TEXT,
    dependencies_json TEXT NOT NULL DEFAULT '[]',
    owned_paths_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending',
    input_json TEXT,
    output_json TEXT,
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    UNIQUE(project_id, run_id, name)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    task_id TEXT,
    run_id INTEGER,
    type TEXT NOT NULL,
    agent TEXT,
    level TEXT NOT NULL DEFAULT 'info',
    message TEXT NOT NULL,
    data_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_project ON events(project_id, id);

CREATE TABLE IF NOT EXISTS research_items (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    query TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    content TEXT,
    score REAL,
    source TEXT NOT NULL,
    metadata_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT,
    iteration INTEGER NOT NULL DEFAULT 0,
    command TEXT NOT NULL,
    status TEXT NOT NULL,
    exit_code INTEGER,
    output TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bugs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    test_run_id TEXT,
    task_id TEXT,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    severity TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    file_path TEXT,
    line_number INTEGER,
    solution TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS provider_usage (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    task_id TEXT,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    capability TEXT NOT NULL,
    status TEXT NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 1,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost REAL NOT NULL DEFAULT 0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_encrypted TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS file_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    path TEXT NOT NULL,
    content TEXT,
    content_hash TEXT NOT NULL,
    size INTEGER NOT NULL,
    task_id TEXT,
    change_type TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_file_versions_project ON file_versions(project_id, path, id);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    task_id TEXT,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    kind TEXT NOT NULL,
    metadata_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    run_id INTEGER NOT NULL,
    phase TEXT NOT NULL,
    data_json TEXT,
    created_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path = settings.database_path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        with self.connect() as connection:
            connection.execute(sql, params)

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self.connect() as connection:
            return connection.execute(sql, params).fetchone()

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self.connect() as connection:
            return connection.execute(sql, params).fetchall()

    def insert(self, table: str, values: dict[str, Any]) -> None:
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        with self.connect() as connection:
            connection.execute(
                f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
                tuple(values.values()),
            )

    def update(self, table: str, values: dict[str, Any], where: dict[str, Any]) -> None:
        assignments = ", ".join(f"{key} = ?" for key in values)
        conditions = " ".join(f"{key} = ?" for key in where)
        with self.connect() as connection:
            connection.execute(
                f"UPDATE {table} SET {assignments} WHERE {conditions}",
                tuple(values.values()) + tuple(where.values()),
            )

    def delete(self, table: str, where: dict[str, Any]) -> None:
        conditions = " ".join(f"{key} = ?" for key in where)
        with self.connect() as connection:
            connection.execute(f"DELETE FROM {table} WHERE {conditions}", tuple(where.values()))


db = Database()


def row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    value = dict(row)
    for key in list(value):
        if key.endswith("_json") and isinstance(value[key], str):
            from .utils import json_loads

            value[key[:-5]] = json_loads(value[key])
            del value[key]
    return value


def create_project_record(
    project_id: str,
    name: str,
    instruction: str,
    target: str,
    framework: str | None,
    requirements: list[str],
    max_iterations: int,
    token_budget: int,
    monetary_budget: float,
    max_duration_seconds: int,
) -> None:
    timestamp = now_iso()
    db.insert(
        "projects",
        {
            "id": project_id,
            "name": name,
            "instruction": instruction,
            "target": target,
            "framework": framework,
            "requirements_json": json_dumps(requirements),
            "max_iterations": max_iterations,
            "token_budget": token_budget,
            "monetary_budget": monetary_budget,
            "max_duration_seconds": max_duration_seconds,
            "created_at": timestamp,
            "updated_at": timestamp,
        },
    )
