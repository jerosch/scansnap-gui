import sys

from PySide6.QtWidgets import QApplication

from . import style
from .window import Window


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("scansnap-gui")
    app.setApplicationDisplayName("ScanSnap")
    app.setDesktopFileName("scansnap-gui")
    theme = style.apply(app)
    w = Window(theme)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
