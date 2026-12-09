from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from cryptography.fernet import Fernet

from .config import SECRET_KEY_PATH


class SecretBox:
    def __init__(self, key_path: Path = SECRET_KEY_PATH):
        self.key_path = key_path
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        env_key = os.getenv("AOGI_ENCRYPTION_KEY")
        if env_key:
            self._fernet = Fernet(env_key.encode())
            return
        if self.key_path.exists():
            key = self.key_path.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(key)
        self._fernet = Fernet(key)

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        return self._fernet.decrypt(value.encode()).decode()


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••"
    return f"{value[:4]}••••{value[-4:]}"


def is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def safe_join(root: Path, relative: str) -> Path:
    """Resolve a user-supplied path and refuse traversal/symlink escapes."""
    if not relative or "\x00" in relative:
        raise ValueError("Invalid path")
    candidate = (root / relative).resolve()
    if not is_relative_to(candidate, root):
        raise ValueError("Path is outside the project workspace")
    return candidate


def clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Construct a minimal environment without inheriting host credentials."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONUNBUFFERED": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "NO_COLOR": "1",
    }
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    forbidden = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
    return {
        key: value
        for key, value in env.items()
        if not any(marker in key.upper() for marker in forbidden) or key in {"PYTHONUNBUFFERED"}
    }


def secret_values(values: Iterable[str]) -> set[str]:
    return {value for value in values if value and len(value) >= 8}
