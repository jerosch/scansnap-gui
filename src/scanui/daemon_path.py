"""Where the daemon's control socket lives (no panelbeater import needed)."""
import os
from pathlib import Path


def socket_path() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/scansnap-gui-{os.getuid()}"
    return Path(base) / "scansnap-gui" / "daemon.sock"
