"""Profile editor dialog: name, output dir, duplex, resolution, panel button."""
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
)

from .profiles import RESOLUTION_CHOICES, Profile

RES_LABELS = {150: "150 dpi (klein)", 200: "200 dpi", 300: "300 dpi (Standard)",
              600: "600 dpi (fein, langsamer)"}


class ProfileDialog(QDialog):
    def __init__(self, profile: Profile, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Profil: {profile.name}")
        self.profile = profile

        form = QFormLayout(self)

        self.name = QLineEdit(profile.name)
        form.addRow("Name", self.name)

        dirrow = QHBoxLayout()
        self.outdir = QLineEdit(profile.output_dir)
        browse = QPushButton("Durchsuchen…")
        browse.clicked.connect(self._browse)
        dirrow.addWidget(self.outdir)
        dirrow.addWidget(browse)
        form.addRow("Zielordner", dirrow)

        self.duplex = QCheckBox("Rückseiten behalten")
        self.duplex.setChecked(profile.duplex)
        self.duplex.setToolTip(
            "Der Scanner erfasst immer beide Seiten; leere Rückseiten werden\n"
            "ohnehin entfernt. Ausgeschaltet werden alle Rückseiten verworfen.")
        form.addRow("Duplex", self.duplex)

        self.resolution = QComboBox()
        for dpi in RESOLUTION_CHOICES:
            self.resolution.addItem(RES_LABELS.get(dpi, f"{dpi} dpi"), dpi)
        self.resolution.setCurrentIndex(max(self.resolution.findData(profile.resolution), 0))
        form.addRow("Auflösung", self.resolution)

        self.button = QCheckBox("Für die Scan-Taste am Gerät verwenden")
        self.button.setChecked(profile.button)
        form.addRow("Scan-Taste", self.button)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Zielordner wählen", self.outdir.text() or "~")
        if d:
            self.outdir.setText(d)

    def result_profile(self) -> Profile:
        self.profile.name = self.name.text().strip() or "Profil"
        self.profile.output_dir = self.outdir.text().strip() or "~/Documents/Scans"
        self.profile.duplex = self.duplex.isChecked()
        self.profile.resolution = self.resolution.currentData()
        self.profile.button = self.button.isChecked()
        return self.profile
