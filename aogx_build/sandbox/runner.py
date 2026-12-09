from __future__ import annotations

import os
import resource
import select
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from ..config import settings
from ..security import clean_env
from ..utils import new_id, now_iso, truncate

IGNORED_DIRS = {".git", "node_modules", ".venv", "venv", ".aogi_deps", "__pycache__", ".next", "dist", "data", ".cache", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


@dataclass
class CommandResult:
    command: list[str]
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False
    backend: str = "restricted-local"
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def as_dict(self) -> dict[str, Any]:
        return {
            "command": self.command,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration_ms": self.duration_ms,
            "timed_out": self.timed_out,
            "backend": self.backend,
            "metadata": self.metadata,
        }


def copy_workspace(source: Path, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(*IGNORED_DIRS))


def available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _limits(cpu_seconds: int, memory_mb: int) -> None:
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 2))
    if memory_mb > 0:
        resource.setrlimit(resource.RLIMIT_AS, (memory_mb * 1024 * 1024, memory_mb * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (128 * 1024 * 1024, 128 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


class _RelayHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        try:
            upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            upstream.connect(self.server.unix_path)
        except OSError:
            return
        self.bridge(self.request, upstream)

    @staticmethod
    def bridge(left: socket.socket, right: socket.socket) -> None:
        sockets = [left, right]
        try:
            while True:
                readable, _, _ = select.select(sockets, [], [], 30)
                if not readable:
                    return
                for source in readable:
                    try:
                        data = source.recv(65536)
                        if not data:
                            return
                        (right if source is left else left).sendall(data)
                    except OSError:
                        return
        finally:
            left.close()
            right.close()


class _RelayServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class _HostProxy:
    """Expose only the namespace-local smoke port on host loopback."""

    def __init__(self, port: int, unix_path: Path) -> None:
        self.server = _RelayServer(("127.0.0.1", port), _RelayHandler)
        self.server.unix_path = str(unix_path)
        self.thread = threading.Thread(target=self.server.serve_forever, name="aogi-smoke-proxy", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


class SandboxManager:
    def __init__(self) -> None:
        self.backend = self._detect_backend()
        self.servers: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _namespace_available() -> bool:
        if not sys.platform.startswith("linux") or not shutil.which("unshare"):
            return False
        try:
            result = subprocess.run(
                ["unshare", "--user", "--map-root-user", "--mount", "--pid", "--fork", "/bin/true"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _detect_backend(self) -> str:
        requested = settings.sandbox_backend
        if requested != "auto":
            return requested
        if shutil.which("docker"):
            return "docker"
        if shutil.which("bwrap"):
            return "bubblewrap"
        if self._namespace_available():
            return "linux-namespaces"
        return "restricted-local" if settings.allow_local_sandbox else "unavailable"

    def status(self) -> dict[str, Any]:
        warnings = {
            "docker": None,
            "bubblewrap": "Bubblewrap isolates files and processes; use network namespaces plus a relay for smoke tests.",
            "linux-namespaces": "Rootless Linux namespaces isolate files, PIDs, and test/build networking. Host-level cgroup and disk quotas are still required.",
            "restricted-local": "Restricted subprocess only: this backend does not isolate host files and must not process untrusted code.",
            "unavailable": "No approved sandbox backend is available. Generated code will not be executed.",
        }
        return {
            "backend": self.backend,
            "docker_available": bool(shutil.which("docker")),
            "bubblewrap_available": bool(shutil.which("bwrap")),
            "namespace_available": self._namespace_available(),
            "full_isolation": self.backend in {"docker", "bubblewrap", "linux-namespaces"},
            "warning": warnings.get(self.backend, "Unknown sandbox backend."),
        }

    def create_worktree(self, project_id: str, run_id: int, task_id: str) -> Path:
        project_root = settings.projects_dir / project_id
        workspace = project_root / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        run_root = settings.runs_dir / project_id / str(run_id)
        worktree = run_root / "worktrees" / task_id
        copy_workspace(workspace, worktree)
        return worktree

    def _docker_command(self, command: list[str], workdir: Path, network: bool, env: dict[str, str] | None = None) -> list[str]:
        is_node = Path(command[0]).name in {"npm", "node", "npx"}
        image = "node:22-slim" if is_node else "python:3.11-slim"
        docker = [
            "docker",
            "run",
            "--rm",
            "--cpus",
            "1.5",
            "--memory",
            "4096m" if is_node else "1536m",
            "--pids-limit",
            "192",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=2g",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--workdir",
            "/workspace",
            "--volume",
            f"{workdir}:/workspace",
            "-e",
            "HOME=/workspace",
            "-e",
            "PATH=/usr/local/bin:/usr/bin:/bin",
        ]
        if (workdir / ".aogi_deps").exists():
            docker.extend(["-e", "PYTHONPATH=/workspace/.aogi_deps"])
        if is_node:
            docker.extend(["-e", "NODE_OPTIONS=--max-old-space-size=2048"])
        for key, value in clean_env(env).items():
            if key not in {"HOME", "PATH", "PYTHONPATH", "NODE_OPTIONS"}:
                docker.extend(["-e", f"{key}={value}"])
        if not network:
            docker.extend(["--network", "none"])
        return [*docker, image, *command]

    def _bubblewrap_command(self, command: list[str], workdir: Path, network: bool) -> list[str]:
        args = [
            "bwrap",
            "--die-with-parent",
            "--unshare-user",
            "--unshare-pid",
            "--unshare-ipc",
            "--unshare-uts",
            "--tmpfs",
            "/",
            "--ro-bind",
            "/usr",
            "/usr",
            "--symlink",
            "usr/bin",
            "/bin",
            "--symlink",
            "usr/sbin",
            "/sbin",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--dir",
            "/etc",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--bind",
            str(workdir),
            "/workspace",
            "--chdir",
            "/workspace",
            "--setenv",
            "HOME",
            "/workspace",
            "--setenv",
            "PATH",
            "/usr/local/bin:/usr/bin:/bin",
        ]
        for name in ("passwd", "group", "hosts", "resolv.conf", "nsswitch.conf", "ld.so.cache"):
            source = Path("/etc") / name
            if source.is_file():
                args.extend(["--ro-bind", str(source), f"/etc/{name}"])
        if Path("/etc/ssl").is_dir():
            args.extend(["--ro-bind", "/etc/ssl", "/etc/ssl"])
        if (workdir / ".aogi_deps").exists():
            args.extend(["--setenv", "PYTHONPATH", "/workspace/.aogi_deps"])
        if Path(command[0]).name in {"npm", "node", "npx"}:
            args.extend(["--setenv", "NODE_OPTIONS", "--max-old-space-size=2048"])
        if not network:
            args.append("--unshare-net")
        return [*args, *command]

    def _namespace_root(self) -> Path:
        settings.runs_dir.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix="aogi-namespace-", dir=settings.runs_dir))

    def _namespace_command(
        self,
        command: list[str],
        workdir: Path,
        rootfs: Path,
        isolate_network: bool,
        relay_socket: str | None = None,
        relay_port: int | None = None,
    ) -> list[str]:
        launcher = Path(__file__).with_name("namespace.py")
        args = [
            "unshare",
            "--user",
            "--map-root-user",
            "--mount",
            "--pid",
            "--fork",
            "--kill-child",
        ]
        if isolate_network:
            args.append("--net")
        args.extend(
            [
                "--mount-proc",
                sys.executable,
                str(launcher),
                "--rootfs",
                str(rootfs),
                "--workdir",
                str(workdir),
            ]
        )
        if isolate_network:
            args.append("--isolated-network")
        if relay_socket:
            args.extend(["--relay-socket", relay_socket, "--relay-port", str(relay_port)])
        return [*args, "--", *command]

    def run(
        self,
        command: list[str],
        workdir: Path,
        timeout: int = 120,
        env: dict[str, str] | None = None,
        network: bool = False,
        cpu_seconds: int | None = None,
        memory_mb: int = 1024,
    ) -> CommandResult:
        if not command:
            raise ValueError("Command cannot be empty")
        workdir = workdir.resolve()
        if not workdir.is_dir():
            raise ValueError("Sandbox working directory does not exist")
        if self.backend == "unavailable":
            return CommandResult(command, 126, "", "No approved sandbox backend is available.", 0, backend="unavailable")
        actual_command = command
        backend = self.backend
        if backend not in {"docker", "bubblewrap", "linux-namespaces", "restricted-local"} or (backend == "restricted-local" and not settings.allow_local_sandbox):
            return CommandResult(command, 126, "", "No approved sandbox backend is available.", 0, backend="unavailable")
        namespace_root: Path | None = None
        if backend == "docker":
            actual_command = self._docker_command(command, workdir, network, env)
        elif backend == "bubblewrap":
            actual_command = self._bubblewrap_command(command, workdir, network)
        elif backend == "linux-namespaces":
            namespace_root = self._namespace_root()
            actual_command = self._namespace_command(command, workdir, namespace_root, isolate_network=not network)
        process_env = clean_env(env)
        if backend == "linux-namespaces":
            process_env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
            process_env["HOME"] = "/workspace"
            if (workdir / ".aogi_deps").exists():
                process_env["PYTHONPATH"] = "/workspace/.aogi_deps"
        else:
            process_env["HOME"] = str(workdir)
            if (workdir / ".aogi_deps").exists():
                process_env["PYTHONPATH"] = str(workdir / ".aogi_deps")
        is_node = Path(command[0]).name in {"npm", "node", "npx"}
        if is_node:
            memory_mb = max(memory_mb, 4096)
            process_env["NODE_OPTIONS"] = "--max-old-space-size=2048"
        started = time.monotonic()
        try:
            process = subprocess.Popen(
                actual_command,
                cwd=workdir,
                env=process_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                errors="replace",
                start_new_session=True,
                preexec_fn=None if backend in {"docker", "bubblewrap"} else lambda: _limits(cpu_seconds or timeout + 5, 0 if is_node else memory_mb),  # noqa: PLW1509 - resource limits are intentional
            )
        except Exception:
            if namespace_root:
                shutil.rmtree(namespace_root, ignore_errors=True)
            raise
        timed_out = False
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
        finally:
            if namespace_root:
                shutil.rmtree(namespace_root, ignore_errors=True)
        duration_ms = int((time.monotonic() - started) * 1000)
        return CommandResult(
            command=command,
            exit_code=process.returncode,
            stdout=truncate(stdout or "", 500000),
            stderr=truncate(stderr or "", 500000),
            duration_ms=duration_ms,
            timed_out=timed_out,
            backend=backend,
            metadata={"network": network, "memory_mb": memory_mb, "timeout": timeout},
        )

    def start_server(self, project_id: str, workdir: Path, command: list[str], env: dict[str, str] | None = None) -> dict[str, Any]:
        self.stop_server(project_id)
        if self.backend not in {"docker", "bubblewrap", "linux-namespaces", "restricted-local"} or (self.backend == "restricted-local" and not settings.allow_local_sandbox):
            raise RuntimeError("No approved sandbox backend is available; refusing to execute generated code on the host")
        port = available_port()
        command = [part.replace("{port}", str(port)) for part in command]
        server_env = clean_env(env)
        server_env.update({"HOST": "127.0.0.1", "PORT": str(port), "PYTHONUNBUFFERED": "1"})
        if (workdir / ".aogi_deps").exists():
            server_env["PYTHONPATH"] = str(workdir / ".aogi_deps")
        log_path = settings.runs_dir / project_id / f"server-{new_id('log')}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = log_path.open("w", encoding="utf-8")
        namespace_root: Path | None = None
        proxy: _HostProxy | None = None
        relay_socket: Path | None = None
        relay_link: Path | None = None
        container: str | None = None
        actual_command = command
        process: subprocess.Popen[str] | None = None
        if self.backend == "docker":
            container = f"aogi-{project_id}-{new_id('container')}"
            actual_command = self._docker_command(command, workdir, True, server_env)
            actual_command[2:2] = ["-d", "--name", container, "--publish", f"127.0.0.1:{port}:{port}"]
        elif self.backend == "bubblewrap":
            actual_command = self._bubblewrap_command(command, workdir, True)
        elif self.backend == "linux-namespaces":
            namespace_root = self._namespace_root()
            relay_link = Path("/tmp") / f"aogi-relay-{new_id('link')}"
            relay_link.symlink_to(workdir, target_is_directory=True)
            relay_socket = relay_link / ".aogi-relay.sock"
            server_env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
            server_env["HOME"] = "/workspace"
            if (workdir / ".aogi_deps").exists():
                server_env["PYTHONPATH"] = "/workspace/.aogi_deps"
            actual_command = self._namespace_command(
                command,
                workdir,
                namespace_root,
                isolate_network=True,
                relay_socket=f"/workspace/{relay_socket.name}",
                relay_port=port,
            )
            proxy = _HostProxy(port, relay_socket)
        try:
            if container:
                started = subprocess.run(actual_command, capture_output=True, text=True, timeout=30, check=False)
                if started.returncode != 0:
                    raise RuntimeError(f"Docker server failed to start: {started.stderr.strip()}")
            else:
                process = subprocess.Popen(
                    actual_command,
                    cwd=workdir,
                    env=server_env,
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                    text=True,
                    start_new_session=True,
                )
        except Exception:
            if container:
                subprocess.run(["docker", "rm", "-f", container], capture_output=True, check=False)
            if proxy:
                proxy.stop()
            if namespace_root:
                shutil.rmtree(namespace_root, ignore_errors=True)
            if relay_socket:
                relay_socket.unlink(missing_ok=True)
            if relay_link:
                relay_link.unlink(missing_ok=True)
            log_handle.close()
            raise
        record = {
            "process": process,
            "port": port,
            "log_path": log_path,
            "log_handle": log_handle,
            "command": command,
            "started_at": now_iso(),
            "namespace_root": namespace_root,
            "proxy": proxy,
            "relay_socket": relay_socket,
            "relay_link": relay_link,
            "backend": self.backend,
            "container": container,
        }
        self.servers[project_id] = record
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if container:
                inspected = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", container], capture_output=True, text=True, check=False)
                if inspected.stdout.strip() != "true":
                    logs = subprocess.run(["docker", "logs", "--tail", "4000", container], capture_output=True, text=True, check=False)
                    self.stop_server(project_id)
                    raise RuntimeError(f"Server exited during startup: {logs.stdout}{logs.stderr}")
            elif process and process.poll() is not None:
                log_handle.flush()
                output = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
                self.stop_server(project_id)
                raise RuntimeError(f"Server exited during startup: {output}")
            try:
                response = httpx.get(f"http://127.0.0.1:{port}/", timeout=1)
                if response.status_code < 500:
                    if container:
                        logs = subprocess.run(["docker", "logs", "--tail", "4000", container], capture_output=True, text=True, check=False)
                        log_handle.write(logs.stdout + logs.stderr)
                        log_handle.flush()
                    return {"port": port, "url": f"http://127.0.0.1:{port}", "pid": process.pid if process else 0, "log_path": str(log_path), "backend": self.backend}
            except httpx.HTTPError:
                pass
            time.sleep(0.4)
        log_handle.flush()
        log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
        if container:
            logs = subprocess.run(["docker", "logs", "--tail", "4000", container], capture_output=True, text=True, check=False)
            log_tail += logs.stdout + logs.stderr
        self.stop_server(project_id)
        raise TimeoutError(f"Server did not become ready within 45 seconds. Log: {log_tail}")

    def stop_server(self, project_id: str) -> None:
        record = self.servers.pop(project_id, None)
        if not record:
            return
        process = record.get("process")
        container = record.get("container")
        if container:
            subprocess.run(["docker", "rm", "-f", container], capture_output=True, check=False)
        elif process and process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
        proxy = record.get("proxy")
        if proxy:
            proxy.stop()
        namespace_root = record.get("namespace_root")
        if namespace_root:
            shutil.rmtree(namespace_root, ignore_errors=True)
        relay_socket = record.get("relay_socket")
        if relay_socket:
            relay_socket.unlink(missing_ok=True)
        relay_link = record.get("relay_link")
        if relay_link:
            relay_link.unlink(missing_ok=True)
        log_handle = record.get("log_handle")
        if log_handle:
            log_handle.close()


sandbox_manager = SandboxManager()
