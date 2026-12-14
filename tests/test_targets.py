from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from aogx_build.agents.developer import DeveloperAgent
from aogx_build.targets import get_target, list_targets


def sample_specification() -> dict:
    return {
        "name": "Tabunganku",
        "slug": "tabunganku",
        "summary": "Aplikasi tabungan modern.",
        "instruction": "Buatkan aplikasi tabungan dengan dashboard dan penyimpanan permanen.",
        "features": ["Dashboard", "Pemasukan", "Pengeluaran", "Penyimpanan permanen"],
        "acceptance_criteria": [{"id": "AC-1", "description": "App starts"}],
    }


@pytest.mark.parametrize("target", ["static-web", "streamlit-github", "flask", "fastapi", "react", "nextjs"])
def test_target_generates_real_files(tmp_path: Path, target: str):
    adapter = get_target(target)
    specification = sample_specification()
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


@pytest.mark.parametrize("target", ["streamlit-github", "fastapi"])
def test_generated_test_suites_pass(tmp_path: Path, target: str):
    """Suite tes bawaan template harus lulus pada aplikasi yang dihasilkan.

    Ini mengunci perbaikan kualitas template (verifikasi created_at, jalur
    error basis data, validasi input) agar regresi tidak lolos ke build.
    Flask sengaja dilewati karena Flask tidak termasuk dependensi repo ini.
    """
    workdir = tmp_path / target
    workdir.mkdir()
    adapter = get_target(target)
    specification = sample_specification()
    adapter.generate(workdir, specification, adapter.architecture(specification))
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, f"{target}:\n{result.stdout}\n{result.stderr}"


def test_generated_streamlit_app_keeps_defensive_guards(tmp_path: Path):
    """Template aplikasi harus memuat pengaman yang dulu menjadi temuan AI:
    format tanggal sebagai konstanta, tampilan riwayat defensif, dan
    penanganan error basis data."""
    adapter = get_target("streamlit-github")
    specification = sample_specification()
    adapter.generate(tmp_path, specification, adapter.architecture(specification))
    app_source = (tmp_path / "app.py").read_text(encoding="utf-8")
    assert "DATE_FORMAT" in app_source
    assert "row_label" in app_source
    assert "except (ValueError, RuntimeError)" in app_source
    storage_source = (tmp_path / "storage.py").read_text(encoding="utf-8")
    assert "sqlite3.Error" in storage_source
    assert "resolve()" in storage_source
    test_source = (tmp_path / "tests" / "test_storage.py").read_text(encoding="utf-8")
    assert "created_at" in test_source


def test_target_registry():
    assert {item["id"] for item in list_targets()} == {"static-web", "streamlit-github", "react", "nextjs", "flask", "fastapi"}


def test_secret_detector_does_not_match_flask_prose():
    assert not DeveloperAgent._looks_like_secret("Project: flask-dengan-dashboard-transaksi-api-json-dan-penyimpanan")
    assert DeveloperAgent._looks_like_secret("key = sk-1234567890abcdefghijklmnop")
