"""Host port availability helpers (Windows excluded ranges, bind checks)."""

from __future__ import annotations

import socket
import subprocess
import sys


def _parse_excluded_port_range(line: str) -> tuple[int, int] | None:
    parts = line.strip().split("-", maxsplit=1)
    if len(parts) != 2:
        return None
    try:
        start = int(parts[0].strip())
        end = int(parts[1].strip())
    except ValueError:
        return None
    return start, end


def is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def windows_excluded_ports() -> set[int]:
    """Ports reserved by Hyper-V / NAT on Windows (empty on other OS)."""
    if sys.platform != "win32":
        return set()
    try:
        proc = subprocess.run(
            ["netsh", "interface", "ipv4", "show", "excludedportrange", "protocol=tcp"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    if proc.returncode != 0:
        return set()
    excluded: set[int] = set()
    for line in proc.stdout.splitlines():
        parsed = _parse_excluded_port_range(line)
        if parsed is None:
            continue
        start, end = parsed
        if end - start > 500:
            continue
        excluded.update(range(start, end + 1))
    return excluded


def is_port_available(port: int, *, excluded: set[int] | None = None) -> bool:
    if excluded and port in excluded:
        return False
    return not is_port_in_use(port)
