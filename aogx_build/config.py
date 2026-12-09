from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("AOGI_DATA_DIR", ROOT / "data")).resolve()
PROJECTS_DIR = DATA_DIR / "projects"
RUNS_DIR = DATA_DIR / "runs"
UPLOADS_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "aogi.db"
SECRET_KEY_PATH = DATA_DIR / ".encryption_key"

for directory in (DATA_DIR, PROJECTS_DIR, RUNS_DIR, UPLOADS_DIR):
    directory.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class Settings:
    app_name: str = "AOGI.Build"
    version: str = "0.1.0"
    host: str = os.getenv("AOGI_HOST", "0.0.0.0")
    port: int = int(os.getenv("AOGI_PORT", "8000"))
    database_path: Path = DB_PATH
    projects_dir: Path = PROJECTS_DIR
    runs_dir: Path = RUNS_DIR
    request_timeout: float = float(os.getenv("AOGI_PROVIDER_TIMEOUT", "90"))
    max_task_seconds: int = int(os.getenv("AOGI_MAX_TASK_SECONDS", "900"))
    max_run_seconds: int = int(os.getenv("AOGI_MAX_RUN_SECONDS", "7200"))
    sandbox_backend: str = os.getenv("AOGI_SANDBOX_BACKEND", "auto")
    api_token: str | None = os.getenv("AOGI_API_TOKEN")
    allow_local_sandbox: bool = os.getenv("AOGI_ALLOW_LOCAL_SANDBOX", "0") == "1"


settings = Settings()
