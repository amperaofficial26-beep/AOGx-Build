"""Rootless Linux namespace launcher.

This module is executed by ``unshare`` before chroot.  It intentionally uses only
the Python standard library so the generated application never needs AOGI on its
PYTHONPATH.
"""

from __future__ import annotations

import argparse
import ctypes
import fcntl
import os
import select
import shutil
import socket
import struct
import sys
import threading
from pathlib import Path

MS_RDONLY = 1
MS_NOSUID = 2
MS_NODEV = 4
MS_NOEXEC = 8
MS_REMOUNT = 32
MS_BIND = 4096
MS_REC = 16384
MS_PRIVATE = 1 << 18
PR_SET_NO_NEW_PRIVS = 38
LINUX_CAPABILITY_VERSION_3 = 0x20080522
SIOCGIFFLAGS = 0x8913
SIOCSIFFLAGS = 0x8914
IFF_UP = 0x1


class _CapabilityData(ctypes.Structure):
    _fields_ = [("effective", ctypes.c_uint32), ("permitted", ctypes.c_uint32), ("inheritable", ctypes.c_uint32)]


class _CapabilityHeader(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("pid", ctypes.c_int)]


def _mount(source: str | None, target: str | Path, filesystem: str | None, flags: int, data: str | None = None) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    encoded_source = os.fsencode(source) if source is not None else None
    encoded_data = os.fsencode(data) if data is not None else None
    result = libc.mount(encoded_source, os.fsencode(target), os.fsencode(filesystem) if filesystem else None, ctypes.c_ulong(flags), encoded_data)
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), str(target))


def _bind_readonly(source: str, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    _mount(source, target, None, MS_BIND | MS_REC)
    _mount(None, target, None, MS_BIND | MS_REMOUNT | MS_RDONLY)


def _drop_capabilities() -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))
    header = _CapabilityHeader(LINUX_CAPABILITY_VERSION_3, 0)
    data = (_CapabilityData * 2)()
    if libc.capset(ctypes.byref(header), ctypes.byref(data)) != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def _prepare_root(rootfs: Path, workdir: Path) -> None:
    for name in ("usr", "etc", "dev", "proc", "tmp", "workspace"):
        (rootfs / name).mkdir(parents=True, exist_ok=True)
    for name, target in (("bin", "usr/bin"), ("sbin", "usr/sbin"), ("lib", "usr/lib"), ("lib64", "usr/lib64")):
        link = rootfs / name
        if not link.exists() and not link.is_symlink():
            link.symlink_to(target)
    etc_files = {
        "passwd": "/etc/passwd",
        "group": "/etc/group",
        "hosts": "/etc/hosts",
        "resolv.conf": "/etc/resolv.conf",
        "nsswitch.conf": "/etc/nsswitch.conf",
        "ld.so.cache": "/etc/ld.so.cache",
    }
    for name, source in etc_files.items():
        source_path = Path(source)
        if source_path.is_file():
            shutil.copyfile(source_path, rootfs / "etc" / name)
    if not (rootfs / "etc" / "passwd").exists():
        (rootfs / "etc" / "passwd").write_text("root:x:0:0:root:/workspace:/bin/sh\n", encoding="utf-8")
    if not (rootfs / "etc" / "group").exists():
        (rootfs / "etc" / "group").write_text("root:x:0:\n", encoding="utf-8")


def _setup_mounts(rootfs: Path, workdir: Path) -> None:
    _mount(None, "/", None, MS_REC | MS_PRIVATE)
    _bind_readonly("/usr", rootfs / "usr")
    if Path("/etc/ssl").is_dir():
        _bind_readonly("/etc/ssl", rootfs / "etc" / "ssl")
    _mount(str(workdir), rootfs / "workspace", None, MS_BIND | MS_REC)
    _mount("tmpfs", rootfs / "tmp", "tmpfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, "size=2g,mode=1777")
    _mount("tmpfs", rootfs / "dev", "tmpfs", MS_NOSUID | MS_NOEXEC, "size=16m,mode=755")
    for device in ("null", "zero", "full", "random", "urandom"):
        source = Path("/dev") / device
        target = rootfs / "dev" / device
        if source.exists():
            target.touch()
            _mount(str(source), target, None, MS_BIND)
    for name, target in (("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"), ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
        link = rootfs / "dev" / name
        if not link.exists():
            link.symlink_to(target)
    _mount("proc", rootfs / "proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC)


def _bring_loopback_up() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        request = struct.pack("16sh", b"lo", 0)
        flags = struct.unpack("16sh", fcntl.ioctl(sock.fileno(), SIOCGIFFLAGS, request))[1]
        flags |= IFF_UP
        fcntl.ioctl(sock.fileno(), SIOCSIFFLAGS, struct.pack("16sh", b"lo", flags))


def _bridge(left: socket.socket, right: socket.socket) -> None:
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
                    destination = right if source is left else left
                    destination.sendall(data)
                except OSError:
                    return
    finally:
        left.close()
        right.close()


def _serve_relay(listener: socket.socket, port: int, child_pid: int) -> None:
    listener.listen(32)
    listener.settimeout(0.25)
    while True:
        try:
            waited, status = os.waitpid(child_pid, os.WNOHANG)
        except ChildProcessError:
            waited = child_pid
            status = 0
        if waited == child_pid:
            os._exit(os.waitstatus_to_exitcode(status) if os.WIFEXITED(status) else 128 + os.WTERMSIG(status))
        try:
            client, _ = listener.accept()
        except TimeoutError:
            continue
        except OSError:
            os._exit(1)
        threading.Thread(target=_relay_connection, args=(client, port), daemon=True).start()


def _relay_connection(client: socket.socket, port: int) -> None:
    try:
        upstream = socket.create_connection(("127.0.0.1", port), timeout=2)
    except OSError:
        client.close()
        return
    _bridge(client, upstream)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rootfs", required=True)
    parser.add_argument("--workdir", required=True)
    parser.add_argument("--relay-socket")
    parser.add_argument("--relay-port", type=int)
    parser.add_argument("--isolated-network", action="store_true")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("a command is required")
    rootfs = Path(args.rootfs).resolve()
    workdir = Path(args.workdir).resolve()
    _prepare_root(rootfs, workdir)
    _setup_mounts(rootfs, workdir)
    os.chroot(rootfs)
    os.chdir("/workspace")
    if args.isolated_network:
        _bring_loopback_up()
    _drop_capabilities()
    if args.relay_socket:
        socket_path = Path(args.relay_socket)
        socket_path.parent.mkdir(parents=True, exist_ok=True)
        if socket_path.exists() or socket_path.is_symlink():
            socket_path.unlink()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(socket_path))
        socket_path.chmod(0o600)
        child_pid = os.fork()
        if child_pid == 0:
            listener.close()
            os.execvpe(command[0], command, os.environ)
        _serve_relay(listener, int(args.relay_port or 0), child_pid)
        return 1
    os.execvpe(command[0], command, os.environ)
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - launcher boundary must report setup failures
        print(f"Namespace sandbox failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(126)
