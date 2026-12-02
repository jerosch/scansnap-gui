"""Scan worker: runs one panelbeater scan in a QThread."""
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from panelbeater.config import Config
from panelbeater.output import finish as output_finish
from panelbeater.scanning import scan_to_dir


class ScanWorker(QThread):
    """One host-driven scan: register -> profile -> batch -> PDF."""

    log = Signal(str)
    done = Signal(bool, str)

    def __init__(self, cfg: Config, parent=None):
        super().__init__(parent)
        self.cfg = cfg

    def run(self):
        cfg = self.cfg
        host = cfg.get("scanner", "auto")
        if host in ("", "auto"):
            from panelbeater.protocol import discover
            found = discover()
            if not found:
                self.done.emit(False, "Scanner nicht gefunden")
                return
            host = found[0]
        work = Path(tempfile.mkdtemp(prefix="scanui-"))
        try:
            n = scan_to_dir(
                host,
                cfg.host_id,
                str(work / "page"),
                prof_id=cfg.get("prof_id"),
                max_sheets=int(cfg.num("max_sheets", 100)),
                user_id=cfg.get("user_id"),
                log=self.log.emit,
            )
            if not n:
                self.done.emit(False, "Nichts gescannt (Papier eingelegt?)")
                return
            pages = sorted(str(p) for p in work.glob("page-*.jpg"))
            final = output_finish(pages, time.strftime("%Y%m%d-%H%M%S"), cfg,
                                  log=self.log.emit)
            self.done.emit(True, str(final))
        except Exception as exc:  # noqa: BLE001 — the UI must not die
            self.done.emit(False, f"Fehler: {exc}")
        finally:
            for p in work.glob("*"):
                p.unlink(missing_ok=True)
            work.rmdir()
