"""Scan worker: runs one panelbeater scan in a QThread."""
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from panelbeater.config import Config
from panelbeater.output import finish as output_finish
from panelbeater.scanning import scan_to_dir

from .profiles import Profile


class ScanWorker(QThread):
    """One host-driven scan: register -> profile -> batch -> PDF."""

    log = Signal(str)
    done = Signal(bool, str)

    def __init__(self, cfg: Config, profile: Profile, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.profile = profile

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
            if not self.profile.duplex:
                # Sides are numbered sequentially: odd = front, even = back.
                fronts = [p for p in pages
                          if int(Path(p).stem.split("-")[-1]) % 2 == 1]
                self.log.emit(f"einseitig: {len(pages) - len(fronts)} Rückseite(n) verworfen")
                pages = fronts
            # Profile output dir wins over the global config.
            cfg2 = Config({**cfg.values, "output_dir": self.profile.output_dir})
            final = output_finish(pages, time.strftime("%Y%m%d-%H%M%S"), cfg2,
                                  log=self.log.emit)
            self.done.emit(True, str(final))
        except Exception as exc:  # noqa: BLE001 — the UI must not die
            self.done.emit(False, f"Fehler: {exc}")
        finally:
            for p in work.glob("*"):
                p.unlink(missing_ok=True)
            work.rmdir()
