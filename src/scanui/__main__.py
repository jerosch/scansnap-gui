import sys

from PySide6.QtWidgets import QApplication

from .window import Window


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("scansnap-gui")
    w = Window()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
