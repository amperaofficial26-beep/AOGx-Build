from __future__ import annotations

import os
import tempfile

os.environ["AOGI_DATA_DIR"] = tempfile.mkdtemp(prefix="aogi-tests-")
os.environ["AOGI_ALLOW_LOCAL_SANDBOX"] = "1"
os.environ["AOGI_SANDBOX_BACKEND"] = "restricted-local"

from cryptography.fernet import Fernet

os.environ["AOGI_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

import pytest
from fastapi.testclient import TestClient

from aogx_build.db import db
from aogx_build.main import app


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_database():
    tables = [
        "events",
        "file_versions",
        "artifacts",
        "checkpoints",
        "provider_usage",
        "test_runs",
        "bugs",
        "research_items",
        "tasks",
        "projects",
        "settings",
    ]
    with db.connect() as connection:
        for table in tables:
            connection.execute(f"DELETE FROM {table}")
    yield
