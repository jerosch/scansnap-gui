"""First-page thumbnails of PDFs, rendered with poppler's pdftoppm in the
background and cached in ~/.cache/scansnap-gui/thumbs (keyed by path,
size and mtime)."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

CACHE = Path("~/.cache/scansnap-gui/thumbs").expanduser()
WIDTH = 220  # px; shown at ~110 so it stays sharp on HiDPI


def cache_file(pdf: Path) -> Path:
    st = pdf.stat()
    key = hashlib.sha1(f"{pdf.resolve()}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()
    return CACHE / f"{key}.png"


class _Signals(QObject):
    ready = Signal(str, str)  # pdf path, png path


class _Job(QRunnable):
    def __init__(self, pdf: Path, out: Path, signals: _Signals):
        super().__init__()
        self.pdf, self.out, self.signals = pdf, out, signals

    def run(self):
        tool = shutil.which("pdftoppm")
        if not tool:
            return
        CACHE.mkdir(parents=True, exist_ok=True)
        stem = self.out.with_suffix("")
        try:
            subprocess.run([tool, "-png", "-f", "1", "-l", "1", "-singlefile",
                            "-scale-to-x", str(WIDTH), "-scale-to-y", "-1",
                            str(self.pdf), str(stem)],
                           check=True, capture_output=True, timeout=30)
        except (subprocess.SubprocessError, OSError):
            return
        if self.out.exists():
            self.signals.ready.emit(str(self.pdf), str(self.out))


class Thumbnailer(QObject):
    """Ask for a thumbnail; `ready(pdf, png)` fires when it exists."""

    ready = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self._signals = _Signals()
        self._signals.ready.connect(self.ready)
        self._pending: set[str] = set()
        self._jobs: list[_Job] = []

    def request(self, pdf: Path) -> str | None:
        """The cached PNG if there is one; otherwise start rendering."""
        try:
            out = cache_file(pdf)
        except OSError:
            return None
        if out.exists():
            return str(out)
        if str(out) not in self._pending:
            self._pending.add(str(out))
            job = _Job(pdf, out, self._signals)
            job.setAutoDelete(False)
            self._jobs.append(job)  # keep the Python object alive while it runs
            self.pool.start(job)
        return None
