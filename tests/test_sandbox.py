from __future__ import annotations

import os
from pathlib import Path

import httpx
import pytest

from aogx_build.sandbox.runner import SandboxManager
from aogx_build.security import safe_join


def test_safe_join_blocks_traversal_and_symlink(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "ok.txt").write_text("ok", encoding="utf-8")
    assert safe_join(root, "ok.txt") == root / "ok.txt"
    try:
        safe_join(root, "../secret.txt")
    except ValueError:
        pass
    else:
        raise AssertionError("traversal was not blocked")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (root / "link.txt").symlink_to(outside)
    try:
        safe_join(root, "link.txt")
    except ValueError:
        pass
    else:
        raise AssertionError("symlink escape was not blocked")


def test_unavailable_backend_fails_closed(tmp_path: Path):
    manager = SandboxManager()
    manager.backend = "unavailable"
    result = manager.run(["python3", "-c", "print('must-not-run')"], tmp_path, timeout=5)
    assert result.exit_code == 126
    assert "must-not-run" not in result.stdout
    with pytest.raises(RuntimeError, match="refusing to execute"):
        manager.start_server("unavailable-test", tmp_path, ["python3", "-m", "http.server", "{port}"])


def test_command_timeout_and_clean_environment(tmp_path: Path):
    manager = SandboxManager()
    manager.backend = "restricted-local"
    os.environ["AOGI_TEST_SECRET"] = "must-not-leak"
    result = manager.run(
        ["python3", "-c", "import os; print(os.environ.get('AOGI_TEST_SECRET', 'clean')); print(os.getcwd())"],
        tmp_path,
        timeout=10,
    )
    assert result.success
    assert "clean" in result.stdout
    assert str(tmp_path) in result.stdout
    timeout = manager.run(["python3", "-c", "import time; time.sleep(5)"], tmp_path, timeout=1)
    assert timeout.timed_out
    assert timeout.exit_code != 0


@pytest.mark.skipif(not SandboxManager._namespace_available(), reason="Rootless Linux namespaces are unavailable")
def test_namespace_hides_host_and_isolates_network(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (tmp_path / "host-secret.txt").write_text("secret", encoding="utf-8")
    manager = SandboxManager()
    manager.backend = "linux-namespaces"
    result = manager.run(
        ["python3", "-c", "from pathlib import Path; import socket; print(Path('/host-secret.txt').exists()); print(Path('/workspace').is_dir()); s=socket.socket(); s.settimeout(1); print(s.connect_ex(('1.1.1.1', 443)))"],
        workspace,
        timeout=20,
        network=False,
    )
    assert result.success, result.stderr
    assert result.stdout.splitlines() == ["False", "True", "101"]


@pytest.mark.skipif(not SandboxManager._namespace_available(), reason="Rootless Linux namespaces are unavailable")
def test_namespace_server_smoke_uses_relay(tmp_path: Path):
    (tmp_path / "index.html").write_text("<h1>isolated server</h1>", encoding="utf-8")
    manager = SandboxManager()
    manager.backend = "linux-namespaces"
    try:
        server = manager.start_server("namespace-test", tmp_path, ["python3", "-m", "http.server", "{port}", "--bind", "127.0.0.1"])
        response = httpx.get(server["url"] + "/", timeout=5)
        assert response.status_code == 200
        assert "isolated server" in response.text
        assert server["backend"] == "linux-namespaces"
    finally:
        manager.stop_server("namespace-test")
