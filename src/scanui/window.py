"""Main window: status, scan button, hopper automode, log, recent scans."""
import time
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from panelbeater.config import Config
from panelbeater.protocol import hw_status, local_ip_and_mac
from panelbeater.scanning import hopper_has_paper

from .profiledialog import ProfileDialog
from .profiles import Profile, load as load_profiles, save as save_profiles
from .worker import ScanWorker


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = Config.load()
        self.profiles = load_profiles()
        self.scanning = False
        self.hopper_armed = True
        self.setWindowTitle("ScanSnap")
        self.resize(640, 560)

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel("ScanSnap iX1600")
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        title.setFont(f)
        top.addWidget(title)
        top.addStretch()
        self.status_lbl = QLabel("Scanner: …")
        self.status_lbl.setStyleSheet("color:#888")
        top.addWidget(self.status_lbl)
        lay.addLayout(top)

        row = QHBoxLayout()
        self.scan_btn = QPushButton("  🖨  Jetzt scannen  ")
        b = QFont()
        b.setPointSize(13)
        b.setBold(True)
        self.scan_btn.setFont(b)
        self.scan_btn.setMinimumHeight(52)
        self.scan_btn.clicked.connect(self.start_scan)
        row.addWidget(self.scan_btn, stretch=3)
        self.auto_btn = QPushButton("Automodus: Aus")
        self.auto_btn.setMinimumHeight(52)
        self.auto_btn.setCheckable(True)
        self.auto_btn.toggled.connect(self.toggle_auto)
        row.addWidget(self.auto_btn, stretch=1)
        lay.addLayout(row)

        # --- profile row ---
        prof_row = QHBoxLayout()
        prof_row.addWidget(QLabel("Profil:"))
        self.prof_combo = QComboBox()
        for p in self.profiles:
            self.prof_combo.addItem(p.name)
        self.prof_combo.currentIndexChanged.connect(self.profile_changed)
        prof_row.addWidget(self.prof_combo, stretch=1)
        edit_btn = QPushButton("Bearbeiten…")
        edit_btn.clicked.connect(self.edit_profile)
        prof_row.addWidget(edit_btn)
        new_btn = QPushButton("Neu…")
        new_btn.clicked.connect(self.new_profile)
        prof_row.addWidget(new_btn)
        lay.addLayout(prof_row)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(400)
        lay.addWidget(self.log, stretch=2)

        lay.addWidget(QLabel("Letzte Scans  (Doppelklick öffnet das PDF)"))
        self.files = QListWidget()
        self.files.itemDoubleClicked.connect(
            lambda it: QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(Qt.UserRole)))
        )
        lay.addWidget(self.files, stretch=2)

        refresh = QPushButton("Liste aktualisieren")
        refresh.clicked.connect(self.refresh_files)
        lay.addWidget(refresh)

        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self.poll_status)
        self.status_timer.start(5000)
        self.hopper_timer = QTimer(self)
        self.hopper_timer.timeout.connect(self.poll_hopper)
        self.hopper_timer.setInterval(2000)
        self.worker = None
        self.refresh_files()
        self.poll_status()
        self.append_log("Bereit. Blatt einlegen und „Jetzt scannen“ drücken.")

    # ---- profiles ----
    def current_profile(self) -> Profile:
        return self.profiles[self.prof_combo.currentIndex()]

    def profile_changed(self, _):
        self.refresh_files()

    def reload_combo(self, select: int = -1):
        self.prof_combo.blockSignals(True)
        self.prof_combo.clear()
        for p in self.profiles:
            self.prof_combo.addItem(p.name)
        self.prof_combo.setCurrentIndex(max(0, select))
        self.prof_combo.blockSignals(False)
        self.refresh_files()

    def edit_profile(self):
        idx = self.prof_combo.currentIndex()
        dlg = ProfileDialog(Profile(**asdict(self.profiles[idx])), self)
        if dlg.exec():
            self.profiles[idx] = dlg.result_profile()
            save_profiles(self.profiles)
            self.reload_combo(idx)

    def new_profile(self):
        dlg = ProfileDialog(Profile(name=f"Profil {len(self.profiles) + 1}"), self)
        if dlg.exec():
            self.profiles.append(dlg.result_profile())
            save_profiles(self.profiles)
            self.reload_combo(len(self.profiles) - 1)

    # ---- helpers ----
    def append_log(self, msg):
        self.log.appendPlainText(msg)

    def scanner_host(self):
        host = self.cfg.get("scanner", "auto")
        if host in ("", "auto"):
            from panelbeater.protocol import discover
            found = discover(timeout=1.5)
            host = found[0] if found else ""
        return host

    def poll_status(self):
        host = self.scanner_host()
        if not host:
            self.status_lbl.setText("Scanner: offline")
            self.status_lbl.setStyleSheet("color:#c0392b")
            return
        try:
            _, mac, _ = local_ip_and_mac(host)
            g = hw_status(host, mac)
            paper = "Papier liegt bereit" if not (g[3] & 0x80) else "Leer"
            asleep = bool(g[4] & 0x80)
            txt = f"{host} · {paper}" + (" · schläft" if asleep else "")
            self.status_lbl.setText(txt)
            self.status_lbl.setStyleSheet("color:#2e7d32")
        except OSError:
            self.status_lbl.setText(f"{host} · antwortet nicht")
            self.status_lbl.setStyleSheet("color:#e67e22")

    def poll_hopper(self):
        if self.scanning or not self.auto_btn.isChecked():
            return
        host = self.scanner_host()
        if not host:
            return
        try:
            _, mac, _ = local_ip_and_mac(host)
            has = hopper_has_paper(host, mac)
        except OSError:
            return
        if has and self.hopper_armed:
            self.hopper_armed = False
            self.append_log("Automodus: Papier erkannt — warte 3 s, dann Scan …")
            QTimer.singleShot(3000, self.start_scan)
        if not has:
            self.hopper_armed = True

    def toggle_auto(self, on):
        self.auto_btn.setText("Automodus: An" if on else "Automodus: Aus")
        self.hopper_armed = True
        if on:
            self.hopper_timer.start()
        else:
            self.hopper_timer.stop()

    # ---- scanning ----
    def start_scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.scan_btn.setEnabled(False)
        self.scan_btn.setText("Scanne …")
        self.worker = ScanWorker(self.cfg, self.current_profile(), self)
        self.worker.log.connect(self.append_log)
        self.worker.done.connect(self.scan_done)
        self.worker.start()

    def scan_done(self, ok, msg):
        self.scanning = False
        self.scan_btn.setEnabled(True)
        self.scan_btn.setText("  🖨  Jetzt scannen  ")
        if ok:
            self.append_log(f"✅ Fertig: {msg}")
            self.refresh_files()
        else:
            self.append_log(f"⚠️ {msg}")

    def refresh_files(self):
        self.files.clear()
        out = self.current_profile().expand()
        if not out.is_dir():
            return
        pdfs = sorted(out.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]
        for p in pdfs:
            when = time.strftime("%d.%m. %H:%M", time.localtime(p.stat().st_mtime))
            it = QListWidgetItem(f"{p.name}   ·  {when}")
            it.setData(Qt.UserRole, str(p))
            self.files.addItem(it)
