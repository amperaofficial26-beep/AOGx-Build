from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from aogx_build.agents.developer import DeveloperAgent
from aogx_build.targets import get_target, list_targets


@pytest.mark.parametrize("target", ["static-web", "streamlit-github", "flask", "fastapi", "react", "nextjs"])
def test_target_generates_real_files(tmp_path: Path, target: str):
    adapter = get_target(target)
    specification = {
        "name": "Tabunganku",
        "slug": "tabunganku",
        "summary": "Aplikasi tabungan modern.",
        "instruction": "Buatkan aplikasi tabungan dengan dashboard dan penyimpanan permanen.",
        "features": ["Dashboard", "Pemasukan", "Pengeluaran", "Penyimpanan permanen"],
        "acceptance_criteria": [{"id": "AC-1", "description": "App starts"}],
    }
    architecture = adapter.architecture(specification)
    files = adapter.generate(tmp_path, specification, architecture)
    assert files
    assert (tmp_path / "README.md").is_file()
    assert (tmp_path / "DEPLOYMENT.md").is_file()
    assert (tmp_path / ".env.example").is_file()
    for path in tmp_path.rglob("*.py"):
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for path in tmp_path.rglob("*.json"):
        json.loads(path.read_text(encoding="utf-8"))


def test_target_registry():
    assert {item["id"] for item in list_targets()} == {"static-web", "streamlit-github", "react", "nextjs", "flask", "fastapi"}


def test_secret_detector_does_not_match_flask_prose():
    assert not DeveloperAgent._looks_like_secret("Project: flask-dengan-dashboard-transaksi-api-json-dan-penyimpanan")
    assert DeveloperAgent._looks_like_secret("key = sk-1234567890abcdefghijklmnop")
