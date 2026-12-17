"""Main window: daemon/panel status, scan button, profiles, log, recent scans.

The GUI never talks to the scanner itself. scansnap-daemon is the scanner's
host (it owns the registration, follows the panel, handles the Scan button);
the window reads its state and asks it to scan over the control socket.
"""
import time
from dataclasses import asdict

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import client
from .profiledialog import ProfileDialog
from .profiles import Profile, load as load_profiles, save as save_profiles

GREEN, ORANGE, RED, GREY = "#2e7d32", "#e67e22", "#c0392b", "#888"
SCAN_LABEL = "  🖨  Jetzt scannen  "


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.profiles = load_profiles()
        self.seq = 0
        self.state: dict = {}
        self.last_file = None
        self.setWindowTitle("ScanSnap")
        self.resize(680, 600)

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)

        # ---- header: title + status ----
        top = QHBoxLayout()
        title = QLabel("ScanSnap")
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        title.setFont(f)
        top.addWidget(title)
        top.addStretch()
        col = QVBoxLayout()
        self.service_lbl = QLabel("Dienst: …")
        self.panel_lbl = QLabel("Panel: …")
        for lbl in (self.service_lbl, self.panel_lbl):
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
            lbl.setStyleSheet(f"color:{GREY}")
            col.addWidget(lbl)
        top.addLayout(col)
        lay.addLayout(top)

        # ---- action row ----
        row = QHBoxLayout()
        self.scan_btn = QPushButton(SCAN_LABEL)
        b = QFont()
        b.setPointSize(13)
        b.setBold(True)
        self.scan_btn.setFont(b)
        self.scan_btn.setMinimumHeight(52)
        self.scan_btn.clicked.connect(self.start_scan)
        row.addWidget(self.scan_btn, stretch=3)
        self.service_btn = QPushButton("Dienst starten")
        self.service_btn.setMinimumHeight(52)
        self.service_btn.clicked.connect(self.start_service)
        self.service_btn.hide()
        row.addWidget(self.service_btn, stretch=1)
        lay.addLayout(row)

        # ---- profiles ----
        prof_row = QHBoxLayout()
        prof_row.addWidget(QLabel("Profil:"))
        self.prof_combo = QComboBox()
        self.prof_combo.currentIndexChanged.connect(lambda _: self.refresh_files())
        prof_row.addWidget(self.prof_combo, stretch=1)
        edit_btn = QPushButton("Bearbeiten…")
        edit_btn.clicked.connect(self.edit_profile)
        prof_row.addWidget(edit_btn)
        new_btn = QPushButton("Neu…")
        new_btn.clicked.connect(self.new_profile)
        prof_row.addWidget(new_btn)
        self.del_btn = QPushButton("Löschen")
        self.del_btn.clicked.connect(self.delete_profile)
        prof_row.addWidget(self.del_btn)
        lay.addLayout(prof_row)
        self.button_lbl = QLabel()
        self.button_lbl.setStyleSheet(f"color:{GREY}")
        lay.addWidget(self.button_lbl)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(600)
        lay.addWidget(self.log, stretch=2)

        lay.addWidget(QLabel("Letzte Scans  (Doppelklick öffnet das PDF)"))
        self.files = QListWidget()
        self.files.itemDoubleClicked.connect(
            lambda it: QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(Qt.ItemDataRole.UserRole))))
        lay.addWidget(self.files, stretch=2)

        self.reload_combo(0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)
        self.poll()

    # ---- profiles ----
    def current_profile(self) -> Profile:
        return self.profiles[max(0, self.prof_combo.currentIndex())]

    def reload_combo(self, select: int = 0):
        self.prof_combo.blockSignals(True)
        self.prof_combo.clear()
        for p in self.profiles:
            self.prof_combo.addItem(p.name + ("   ⏺ Scan-Taste" if p.button else ""))
        self.prof_combo.setCurrentIndex(min(max(0, select), len(self.profiles) - 1))
        self.prof_combo.blockSignals(False)
        btn = next((p for p in self.profiles if p.button), None)
        self.button_lbl.setText(
            f"Die Scan-Taste am Gerät scannt mit dem Profil „{btn.name}“." if btn else "")
        self.del_btn.setEnabled(len(self.profiles) > 1)
        self.refresh_files()

    def _store(self, select: int):
        save_profiles(self.profiles)  # also enforces exactly one button profile
        self.profiles = load_profiles()
        self.reload_combo(select)

    def _take_button(self, keep: Profile):
        if keep.button:
            for p in self.profiles:
                if p is not keep:
                    p.button = False

    def edit_profile(self):
        idx = self.prof_combo.currentIndex()
        dlg = ProfileDialog(Profile(**asdict(self.profiles[idx])), self)
        if dlg.exec():
            self.profiles[idx] = dlg.result_profile()
            self._take_button(self.profiles[idx])
            self._store(idx)

    def new_profile(self):
        dlg = ProfileDialog(Profile(name=f"Profil {len(self.profiles) + 1}"), self)
        if dlg.exec():
            self.profiles.append(dlg.result_profile())
            self._take_button(self.profiles[-1])
            self._store(len(self.profiles) - 1)

    def delete_profile(self):
        if len(self.profiles) < 2:
            return
        idx = self.prof_combo.currentIndex()
        p = self.profiles[idx]
        if QMessageBox.question(self, "Profil löschen", f"Profil „{p.name}“ löschen?") \
                != QMessageBox.StandardButton.Yes:
            return
        del self.profiles[idx]
        self._store(max(0, idx - 1))

    # ---- daemon ----
    def poll(self):
        try:
            st = client.status(self.seq)
        except client.DaemonDown:
            self.show_down()
            return
        self.state = st
        for _, line in st.get("log", []):
            self.log.appendPlainText(line)
        self.seq = st.get("seq", self.seq)
        self.service_btn.hide()
        self.service_lbl.setText(f"Dienst läuft · Scanner {st.get('scanner')}"
                                 + ("" if st.get("connected") else " · nicht erreichbar"))
        self.service_lbl.setStyleSheet(f"color:{GREEN if st.get('connected') else ORANGE}")

        if not st.get("selected"):
            panel, colour = "Panel: …", GREY
        elif st.get("ours"):
            if st.get("bound"):
                extra = []
                if st.get("paper"):
                    extra.append("Papier liegt ein")
                if st.get("asleep"):
                    extra.append("schläft")
                panel = "Panel: mit diesem Rechner verbunden" + (" · " + " · ".join(extra) if extra else "")
                colour = GREEN
            else:
                panel, colour = "Panel: verbinde …", ORANGE
        else:
            panel = f"Panel: zeigt auf „{st.get('selected_name')}“ — am Gerät „{st.get('host_name')}“ wählen"
            colour = ORANGE
        self.panel_lbl.setText(panel)
        self.panel_lbl.setStyleSheet(f"color:{colour}")

        ready = bool(st.get("ours") and st.get("bound"))
        if st.get("scanning"):
            self.scan_btn.setEnabled(False)
            self.scan_btn.setText("Scanne …")
        else:
            self.scan_btn.setEnabled(ready)
            self.scan_btn.setText(SCAN_LABEL)
        if st.get("last_file") and st["last_file"] != self.last_file:
            self.last_file = st["last_file"]
            self.refresh_files()

    def show_down(self):
        self.service_lbl.setText("Dienst läuft nicht")
        self.service_lbl.setStyleSheet(f"color:{RED}")
        self.panel_lbl.setText("Panel: unbekannt")
        self.panel_lbl.setStyleSheet(f"color:{GREY}")
        self.scan_btn.setEnabled(False)
        self.service_btn.show()

    def start_service(self):
        ok, msg = client.start_service()
        self.log.appendPlainText("Dienst gestartet." if ok else f"Dienst-Start fehlgeschlagen: {msg}")
        QTimer.singleShot(1500, self.poll)

    def start_scan(self):
        try:
            r = client.scan(self.current_profile())
        except client.DaemonDown:
            self.show_down()
            return
        if not r.get("ok"):
            self.log.appendPlainText(f"⚠️ {r.get('error')}")
        self.poll()

    # ---- files ----
    def refresh_files(self):
        self.files.clear()
        if not self.profiles:
            return
        out = self.current_profile().expand()
        if not out.is_dir():
            return
        pdfs = sorted(out.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)[:25]
        for p in pdfs:
            when = time.strftime("%d.%m. %H:%M", time.localtime(p.stat().st_mtime))
            it = QListWidgetItem(f"{p.name}   ·  {when}")
            it.setData(Qt.ItemDataRole.UserRole, str(p))
            self.files.addItem(it)
