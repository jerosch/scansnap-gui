"""Main window: a status card with the scan action, recent scans as
thumbnails, and a collapsible log.

The GUI never talks to the scanner itself. scansnap-daemon is the scanner's
host (it owns the registration, follows the panel, handles the Scan button);
the window reads its state and asks it to scan over the control socket.
"""
from __future__ import annotations

import re
import time
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import client, style
from .profiledialog import ProfileDialog
from .profiles import Profile, load as load_profiles, save as save_profiles
from .thumbs import Thumbnailer
from .tiles import ROLE_DATE, ROLE_PATH, TILE, TileDelegate

THUMB = QSize(138, 168)


def dot(colour: str, size: int = 14) -> QPixmap:
    """A filled status dot with a soft halo."""
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(colour)
    halo = QColor(c)
    halo.setAlpha(60)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(halo)
    p.drawEllipse(0, 0, size * scale, size * scale)
    p.setBrush(c)
    m = size * scale // 4
    p.drawEllipse(m, m, size * scale - 2 * m, size * scale - 2 * m)
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def page_placeholder(t: style.Theme) -> QPixmap:
    pm = QPixmap(THUMB.width() * 2, THUMB.height() * 2)
    pm.fill(QColor(t.field))
    p = QPainter(pm)
    p.setPen(QColor(t.card_border))
    for i in range(6):
        y = 60 + i * 34
        p.drawLine(30, y, pm.width() - 30 - (i % 3) * 30, y)
    p.end()
    pm.setDevicePixelRatio(2)
    return pm


class Card(QFrame):
    def __init__(self, t: style.Theme, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        if not t.dark:
            fx = QGraphicsDropShadowEffect(self)
            fx.setBlurRadius(24)
            fx.setOffset(0, 3)
            fx.setColor(QColor(16, 24, 40, 28))
            self.setGraphicsEffect(fx)


class Pill(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pill")

    def show_state(self, text: str, colour: str):
        self.setText(f"●  {text}")
        self.setStyleSheet(f"color:{colour}; background:{style.tint(colour, 34)};")


class Window(QMainWindow):
    def __init__(self, theme: style.Theme | None = None):
        super().__init__()
        self.t = theme or style.current()
        self.profiles = load_profiles()
        self.seq = 0
        self.state: dict = {}
        self.last_file: str | None = None
        self.was_scanning = False
        self.thumbs = Thumbnailer(self)
        self.thumbs.ready.connect(self._thumb_ready)
        self.placeholder = QIcon(page_placeholder(self.t))
        self.setWindowTitle("ScanSnap")
        self.setWindowIcon(QIcon.fromTheme("scanner"))
        self.resize(820, 760)
        self.setMinimumSize(780, 560)  # below that the status card's lines crowd

        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(26, 20, 26, 18)
        lay.setSpacing(16)

        lay.addLayout(self._header())
        lay.addWidget(self._status_card())
        self.banner = self._banner()
        lay.addWidget(self.banner)
        lay.addLayout(self._scans_header())
        lay.addWidget(self._scans_grid(), stretch=3)
        lay.addLayout(self._log_section(), stretch=0)

        self.reload_profiles(0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)
        self.poll()

    # ---------------------------------------------------------------- layout
    def _header(self):
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(0)
        title = QLabel("ScanSnap")
        title.setObjectName("title")
        self.subtitle = QLabel("Scanner wird gesucht …")
        self.subtitle.setObjectName("subtitle")
        col.addWidget(title)
        col.addWidget(self.subtitle)
        row.addLayout(col)
        row.addStretch()
        self.service_pill = Pill()
        self.panel_pill = Pill()
        row.addWidget(self.service_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.panel_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        return row

    def _status_card(self):
        card = Card(self.t)
        outer = QVBoxLayout(card)
        outer.setContentsMargins(22, 20, 22, 18)
        outer.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(14)
        self.state_dot = QLabel()
        self.state_dot.setFixedSize(16, 16)
        dotbox = QVBoxLayout()
        dotbox.setContentsMargins(0, 9, 0, 0)  # centre on the title's first line
        dotbox.addWidget(self.state_dot)
        dotbox.addStretch()
        top.addLayout(dotbox)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        self.state_title = QLabel("…")
        self.state_title.setObjectName("stateTitle")
        self.state_hint = QLabel("")
        self.state_hint.setObjectName("hint")
        self.state_hint.setWordWrap(True)
        texts.addWidget(self.state_title)
        texts.addWidget(self.state_hint)
        top.addLayout(texts, stretch=1)

        self.service_btn = QPushButton("Dienst starten")
        self.service_btn.setObjectName("primary")
        self.service_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.service_btn.clicked.connect(self.start_service)
        self.service_btn.hide()
        top.addWidget(self.service_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.scan_btn = QPushButton("Scannen")
        self.scan_btn.setObjectName("primary")
        self.scan_btn.setIcon(QIcon.fromTheme("scanner"))
        self.scan_btn.setIconSize(QSize(20, 20))
        self.scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scan_btn.clicked.connect(self.start_scan)
        top.addWidget(self.scan_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(top)

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        outer.addWidget(self.progress)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color:{self.t.card_border}; background:{self.t.card_border}; max-height:1px; border:none;")
        outer.addWidget(line)

        prof = QHBoxLayout()
        prof.setSpacing(8)
        lbl = QLabel("PROFIL")
        lbl.setObjectName("section")
        prof.addWidget(lbl)
        self.prof_combo = QComboBox()
        self.prof_combo.setMinimumWidth(240)
        self.prof_combo.currentIndexChanged.connect(self._profile_changed)
        prof.addWidget(self.prof_combo)
        for name, tip, slot in (("document-edit", "Profil bearbeiten", self.edit_profile),
                                ("list-add", "Neues Profil", self.new_profile),
                                ("edit-delete", "Profil löschen", self.delete_profile)):
            b = QToolButton()
            b.setIcon(QIcon.fromTheme(name))
            if b.icon().isNull():
                b.setText({"document-edit": "✎", "list-add": "+", "edit-delete": "🗑"}[name])
            b.setToolTip(tip)
            b.clicked.connect(slot)
            prof.addWidget(b)
            if name == "edit-delete":
                self.del_btn = b
        prof.addSpacing(10)
        self.profile_info = QLabel()
        self.profile_info.setObjectName("hint")
        prof.addWidget(self.profile_info, stretch=1)
        outer.addLayout(prof)
        return card

    def _banner(self):
        f = QFrame()
        f.setObjectName("banner")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 9, 8, 9)
        self.banner_text = QLabel()
        self.banner_text.setWordWrap(True)
        h.addWidget(self.banner_text, stretch=1)
        self.banner_open = QToolButton()
        self.banner_open.setObjectName("link")
        self.banner_open.setText("Öffnen")
        self.banner_open.clicked.connect(lambda: self.open_path(self.last_file))
        h.addWidget(self.banner_open)
        close = QToolButton()
        close.setText("✕")
        close.clicked.connect(f.hide)
        h.addWidget(close)
        f.hide()
        return f

    def _scans_header(self):
        row = QHBoxLayout()
        lbl = QLabel("LETZTE SCANS")
        lbl.setObjectName("section")
        row.addWidget(lbl)
        self.folder_lbl = QLabel()
        self.folder_lbl.setObjectName("hint")
        row.addWidget(self.folder_lbl)
        row.addStretch()
        b = QToolButton()
        b.setObjectName("link")
        b.setText("Ordner öffnen")
        b.clicked.connect(lambda: self.open_path(str(self.current_profile().expand())))
        row.addWidget(b)
        return row

    def _scans_grid(self):
        self.files = QListWidget()
        self.files.setObjectName("scans")
        self.files.setViewMode(QListView.ViewMode.IconMode)
        self.files.setIconSize(THUMB)
        self.files.setGridSize(TILE + QSize(6, 6))
        self.files.setResizeMode(QListView.ResizeMode.Adjust)
        self.files.setMovement(QListView.Movement.Static)
        self.files.setUniformItemSizes(True)
        self.files.setMouseTracking(True)
        self.delegate = TileDelegate(self.t, self.files)
        self.files.setItemDelegate(self.delegate)
        self.files.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.files.itemDoubleClicked.connect(lambda it: self.open_path(it.data(ROLE_PATH)))
        self.files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self._file_menu)
        self.files.viewport().installEventFilter(self)
        self.empty_lbl = QLabel("Noch keine Scans in diesem Ordner.")
        self.empty_lbl.setObjectName("hint")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.files)
        v.addWidget(self.empty_lbl)
        self.empty_lbl.hide()
        return box

    def _log_section(self):
        v = QVBoxLayout()
        v.setSpacing(6)
        self.log_toggle = QToolButton()
        self.log_toggle.setText("Details anzeigen")
        self.log_toggle.setCheckable(True)
        self.log_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.log_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.log_toggle.toggled.connect(self._toggle_log)
        v.addWidget(self.log_toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(800)
        self.log.setFixedHeight(170)
        self.log.hide()
        v.addWidget(self.log)
        return v

    def _toggle_log(self, on: bool):
        self.log.setVisible(on)
        self.log_toggle.setText("Details ausblenden" if on else "Details anzeigen")
        self.log_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)

    # -------------------------------------------------------------- profiles
    def current_profile(self) -> Profile:
        return self.profiles[max(0, self.prof_combo.currentIndex())]

    def reload_profiles(self, select: int = 0):
        self.prof_combo.blockSignals(True)
        self.prof_combo.clear()
        for p in self.profiles:
            self.prof_combo.addItem(f"{p.name}  ★" if p.button else p.name)
            if p.button:
                self.prof_combo.setItemData(self.prof_combo.count() - 1,
                                            "Wird von der Scan-Taste am Gerät verwendet",
                                            Qt.ItemDataRole.ToolTipRole)
        self.prof_combo.setCurrentIndex(min(max(0, select), len(self.profiles) - 1))
        self.prof_combo.blockSignals(False)
        self.del_btn.setEnabled(len(self.profiles) > 1)
        self._profile_changed()

    def _profile_changed(self, *_):
        p = self.current_profile()
        bits = [f"{p.resolution} dpi", "beidseitig" if p.duplex else "einseitig"]
        if p.button:
            bits.append("Scan-Taste am Gerät")
        self.profile_info.setText("  ·  ".join(bits))
        self.profile_info.setToolTip(f"Zielordner: {p.expand()}")
        self.refresh_files()

    def _store(self, select: int):
        save_profiles(self.profiles)  # also enforces exactly one button profile
        self.profiles = load_profiles()
        self.reload_profiles(select)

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

    # ---------------------------------------------------------------- daemon
    def set_state(self, title: str, hint: str, colour: str):
        self.state_title.setText(title)
        self.state_hint.setText(hint)
        self.state_dot.setPixmap(dot(colour))

    def poll(self):
        t = self.t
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
        self.subtitle.setText(f"Scanner {st.get('scanner')}  ·  dieser Rechner: {st.get('host_name')}")

        connected = st.get("connected")
        self.service_pill.show_state("Dienst läuft" if connected else "Scanner nicht erreichbar",
                                     t.ok if connected else t.warn)
        sel = st.get("selected")
        scanning = st.get("scanning")
        ready = bool(st.get("ours") and st.get("bound"))
        if not connected:
            self.panel_pill.show_state("Panel unbekannt", t.idle)
            self.set_state("Scanner nicht erreichbar",
                           "Ist der Scanner eingeschaltet und im WLAN?", t.warn)
        elif scanning:
            self.panel_pill.show_state("Panel verbunden", t.ok)
            self.set_state("Scanne …", "Die Seiten werden eingezogen und danach verarbeitet.", t.accent)
        elif ready:
            self.panel_pill.show_state("Panel verbunden", t.ok)
            if st.get("asleep"):
                hint = "Der Scanner schläft; Scannen oder die Taste am Gerät weckt ihn."
            elif st.get("paper"):
                hint = "Papier liegt ein. Hier klicken oder die Scan-Taste am Gerät drücken."
            else:
                hint = "Papier einlegen, dann hier oder an der Scan-Taste des Geräts scannen."
            self.set_state("Bereit", hint, t.ok)
        elif st.get("ours"):
            self.panel_pill.show_state("Verbinde …", t.warn)
            self.set_state("Verbinde mit dem Scanner …", "Das dauert ein paar Sekunden.", t.warn)
        elif sel == "ff" * 8:
            self.panel_pill.show_state("Wechsel läuft", t.warn)
            self.set_state("Panel wechselt den Rechner …", "", t.warn)
        else:
            other = st.get("selected_name") or sel or "einen anderen Rechner"
            self.panel_pill.show_state(f"Panel: {other}", t.warn)
            self.set_state(f"Panel zeigt auf „{other}“",
                           f"Am Display des Scanners oben auf den Namen tippen und "
                           f"„{st.get('host_name')}“ wählen.", t.warn)

        self.scan_btn.show()
        self.scan_btn.setEnabled(ready and not scanning)
        self.scan_btn.setText("Scanne …" if scanning else "Scannen")
        self.progress.setVisible(bool(scanning))

        if self.was_scanning and not scanning:
            if st.get("last_error"):
                self.show_banner(f"Scan fehlgeschlagen: {st['last_error']}", t.bad, link=False)
            elif st.get("last_file"):
                self.show_banner(f"Gespeichert: {Path(st['last_file']).name}", t.ok, link=True)
        self.was_scanning = bool(scanning)
        if st.get("last_file") and st["last_file"] != self.last_file:
            self.last_file = st["last_file"]
            self.refresh_files()

    def show_down(self):
        t = self.t
        self.service_pill.show_state("Dienst läuft nicht", t.bad)
        self.panel_pill.show_state("Panel unbekannt", t.idle)
        self.subtitle.setText("scansnap-daemon ist nicht erreichbar")
        self.set_state("Dienst läuft nicht",
                       "Der Hintergrunddienst verbindet den Scanner mit diesem Rechner.", t.bad)
        self.scan_btn.hide()
        self.progress.hide()
        self.service_btn.show()

    def show_banner(self, text: str, colour: str, link: bool):
        self.banner.setStyleSheet(
            f"QFrame#banner {{ background:{style.tint(colour, 30)}; border:1px solid {style.tint(colour, 90)}; }}")
        self.banner_text.setText(text)
        self.banner_open.setVisible(link)
        self.banner.show()

    def start_service(self):
        ok, msg = client.start_service()
        if not ok:
            self.show_banner(f"Dienst-Start fehlgeschlagen: {msg}", self.t.bad, link=False)
        QTimer.singleShot(1500, self.poll)

    def start_scan(self):
        self.banner.hide()
        try:
            r = client.scan(self.current_profile())
        except client.DaemonDown:
            self.show_down()
            return
        if not r.get("ok"):
            self.show_banner(r.get("error") or "Scan nicht möglich", self.t.warn, link=False)
        self.poll()

    # ----------------------------------------------------------------- files
    def open_path(self, path: str | None):
        if path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _file_menu(self, pos):
        it = self.files.itemAt(pos)
        if not it:
            return
        path = it.data(ROLE_PATH)
        m = QMenu(self)
        a = QAction("Öffnen", m)
        a.triggered.connect(lambda: self.open_path(path))
        m.addAction(a)
        b = QAction("Im Ordner zeigen", m)
        b.triggered.connect(lambda: self.open_path(str(Path(path).parent)))
        m.addAction(b)
        m.exec(self.files.mapToGlobal(pos))

    def refresh_files(self):
        self.files.clear()
        if not self.profiles:
            return
        out = self.current_profile().expand()
        self.folder_lbl.setText(f"  {out}")
        pdfs = sorted(out.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)[:40] \
            if out.is_dir() else []
        self.empty_lbl.setVisible(not pdfs)
        self.files.setVisible(bool(pdfs))
        for p in pdfs:
            when = time.strftime("%d.%m.%Y  %H:%M", time.localtime(p.stat().st_mtime))
            # the date prefix (ours YYYY-MM-DD_, ScanSnap Home's MMDDYYYY_) is
            # repeated in the date line, so the tile shows the title only
            it = QListWidgetItem(re.sub(r"^(\d{4}-\d{2}-\d{2}|\d{8})_", "", p.stem) or p.stem)
            it.setData(ROLE_PATH, str(p))
            it.setData(ROLE_DATE, when)
            it.setToolTip(f"{p.name}\n{when}")
            it.setSizeHint(self.delegate.tile)
            png = self.thumbs.request(p)
            it.setIcon(QIcon(png) if png else self.placeholder)
            self.files.addItem(it)

    def eventFilter(self, obj, ev):
        if obj is self.files.viewport() and ev.type() == QEvent.Type.Resize:
            self._spread_tiles(ev.size().width())
        return super().eventFilter(obj, ev)

    def _spread_tiles(self, avail: int):
        """Widen the cells so whole tiles fill the row instead of leaving a gap."""
        gap = 6
        usable = avail - 4  # a little slack, so a row never wraps by a pixel
        cols = max(1, usable // (TILE.width() + gap))
        cell = QSize(usable // cols, TILE.height() + gap)
        if cell != self.files.gridSize():
            self.delegate.tile = QSize(cell.width() - gap, TILE.height())
            self.files.setGridSize(cell)
            for i in range(self.files.count()):
                self.files.item(i).setSizeHint(self.delegate.tile)
            self.files.doItemsLayout()

    def _thumb_ready(self, pdf: str, png: str):
        for i in range(self.files.count()):
            it = self.files.item(i)
            if it.data(ROLE_PATH) == pdf:
                it.setIcon(QIcon(png))
                break
