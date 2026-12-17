"""Talk to scansnap-daemon over its Unix control socket."""
from __future__ import annotations

import json
import socket
import subprocess
from dataclasses import asdict

from .daemon_path import socket_path
from .profiles import Profile

SERVICE = "scansnap-daemon.service"


class DaemonDown(ConnectionError):
    pass


def request(msg: dict, timeout: float = 3.0) -> dict:
    path = socket_path()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(str(path))
            s.sendall(json.dumps(msg).encode() + b"\n")
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
    except (FileNotFoundError, ConnectionRefusedError, socket.timeout, OSError) as exc:
        raise DaemonDown(str(exc)) from exc
    return json.loads(buf or b"{}")


def status(since: int = 0) -> dict:
    return request({"cmd": "status", "since": since})


def scan(profile: Profile) -> dict:
    return request({"cmd": "scan", "profile": asdict(profile)})


def start_service() -> tuple[bool, str]:
    r = subprocess.run(["systemctl", "--user", "start", SERVICE],
                       capture_output=True, text=True, timeout=20)
    return r.returncode == 0, (r.stderr or r.stdout).strip()
