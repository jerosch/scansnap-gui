"""Look and feel: Fusion, light/dark from the desktop, one accent colour."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Theme:
    dark: bool
    bg: str
    card: str
    card_border: str
    text: str
    muted: str
    accent: str
    accent_hover: str
    accent_text: str
    ok: str
    warn: str
    bad: str
    idle: str
    field: str


LIGHT = Theme(False, bg="#f4f5f7", card="#ffffff", card_border="#e3e5e9", text="#1d2330",
              muted="#6b7280", accent="#2f6fed", accent_hover="#255ed0", accent_text="#ffffff",
              ok="#1f9d55", warn="#d97706", bad="#dc2626", idle="#9ca3af", field="#f7f8fa")
DARK = Theme(True, bg="#16181d", card="#1f2229", card_border="#2c3038", text="#e6e8ec",
             muted="#9aa1ad", accent="#4c8dff", accent_hover="#6aa0ff", accent_text="#0b1020",
             ok="#34d399", warn="#fbbf24", bad="#f87171", idle="#6b7280", field="#262a32")


def current() -> Theme:
    app = QApplication.instance()
    try:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return DARK
        if scheme == Qt.ColorScheme.Light:
            return LIGHT
    except AttributeError:
        pass
    # Unknown: judge by the window colour the platform hands us.
    return DARK if app.palette().color(QPalette.ColorRole.Window).lightness() < 128 else LIGHT


def apply(app: QApplication, theme: Theme | None = None) -> Theme:
    """Style the app. `theme` forces light or dark; default follows the desktop
    (the SCANSNAP_THEME=light|dark environment variable overrides it)."""
    import os

    app.setStyle("Fusion")
    forced = os.environ.get("SCANSNAP_THEME", "").lower()
    t = theme or {"light": LIGHT, "dark": DARK}.get(forced) or current()
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.bg, QPalette.ColorRole.WindowText: t.text,
        QPalette.ColorRole.Base: t.field, QPalette.ColorRole.AlternateBase: t.card,
        QPalette.ColorRole.Text: t.text, QPalette.ColorRole.Button: t.card,
        QPalette.ColorRole.ButtonText: t.text, QPalette.ColorRole.Highlight: t.accent,
        QPalette.ColorRole.HighlightedText: t.accent_text, QPalette.ColorRole.ToolTipBase: t.card,
        QPalette.ColorRole.ToolTipText: t.text, QPalette.ColorRole.PlaceholderText: t.muted,
        QPalette.ColorRole.Link: t.accent,
    }
    for role, colour in roles.items():
        pal.setColor(role, QColor(colour))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(t.muted))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(t.muted))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(t))
    return t


def stylesheet(t: Theme) -> str:
    return f"""
    QWidget {{ font-size: 10.5pt; }}
    QMainWindow, QDialog {{ background: {t.bg}; }}
    QLabel#title {{ font-size: 17pt; font-weight: 700; }}
    QLabel#subtitle, QLabel.muted, QLabel#hint, QLabel#section {{ color: {t.muted}; }}
    QLabel#section {{ font-size: 9pt; font-weight: 600; letter-spacing: 1px; }}
    QLabel#stateTitle {{ font-size: 15pt; font-weight: 650; }}
    QFrame#card {{ background: {t.card}; border: 1px solid {t.card_border}; border-radius: 14px; }}
    QFrame#banner {{ border-radius: 10px; }}
    QLabel#pill {{ border-radius: 11px; padding: 3px 11px; font-size: 9pt; font-weight: 600; }}

    QPushButton {{
        background: {t.card}; border: 1px solid {t.card_border}; border-radius: 9px;
        padding: 7px 14px;
    }}
    QPushButton:hover {{ border-color: {t.accent}; }}
    QPushButton:disabled {{ color: {t.muted}; }}
    QPushButton#primary {{
        background: {t.accent}; color: {t.accent_text}; border: none; border-radius: 12px;
        font-size: 12.5pt; font-weight: 700; padding: 12px 26px;
    }}
    QPushButton#primary:hover {{ background: {t.accent_hover}; }}
    QPushButton#primary:disabled {{ background: {t.card_border}; color: {t.muted}; }}
    QToolButton {{ border: none; border-radius: 8px; padding: 5px; color: {t.muted}; }}
    QToolButton:hover {{ background: {t.field}; color: {t.text}; }}
    QToolButton#link {{ color: {t.accent}; font-weight: 600; padding: 2px 6px; }}

    QComboBox, QLineEdit {{
        background: {t.field}; border: 1px solid {t.card_border}; border-radius: 9px;
        padding: 7px 10px; min-height: 18px;
    }}
    QComboBox:hover, QLineEdit:focus {{ border-color: {t.accent}; }}
    QComboBox {{ combobox-popup: 0; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox QAbstractItemView {{
        background: {t.card}; border: 1px solid {t.card_border}; border-radius: 8px;
        padding: 4px; outline: none; color: {t.text};
        selection-background-color: {t.accent}; selection-color: {t.accent_text};
    }}
    QComboBox QAbstractItemView::item {{
        min-height: 26px; padding: 2px 10px; border-radius: 6px;
        color: {t.text}; background: transparent;
    }}
    QComboBox QAbstractItemView::item:hover {{ background: {t.field}; color: {t.text}; }}
    QComboBox QAbstractItemView::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
    QCheckBox {{ spacing: 8px; }}

    QProgressBar {{ background: {t.field}; border: none; border-radius: 3px; max-height: 6px; }}
    QProgressBar::chunk {{ background: {t.accent}; border-radius: 3px; }}

    QListWidget#scans {{ background: transparent; border: none; outline: none; }}
    QListWidget#scans::item {{ margin: 0; padding: 0; border: none; background: transparent; }}

    QPlainTextEdit#log {{
        background: {t.field}; border: 1px solid {t.card_border}; border-radius: 10px;
        font-family: monospace; font-size: 9pt; color: {t.muted}; padding: 6px;
    }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t.card_border}; border-radius: 4px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QMenu {{ background: {t.card}; border: 1px solid {t.card_border}; border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}
    """


def tint(colour: str, alpha: int) -> str:
    """`colour` as rgba() with the given alpha (0-255), for soft backgrounds."""
    c = QColor(colour)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"
