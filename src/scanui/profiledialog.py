"""Profile editor dialog: name, output dir, duplex, resolution."""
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

from .profiles import NETWORK_FIXED_RESOLUTION, Profile, RESOLUTION_CHOICES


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

        self.duplex = QCheckBox("Duplex (beide Seiten behalten)")
        self.duplex.setChecked(profile.duplex)
        self.duplex.setToolTip(
            "Der Scanner erfasst über WLAN immer beide Seiten.\n"
            "Ohne Duplex werden die Rückseiten nach dem Scan verworfen."
        )
        form.addRow("Duplex", self.duplex)

        self.resolution = QComboBox()
        for dpi in RESOLUTION_CHOICES:
            self.resolution.addItem(f"{dpi} dpi", dpi)
        idx = self.resolution.findData(profile.resolution)
        self.resolution.setCurrentIndex(max(idx, 0))
        for i in range(self.resolution.count()):
            if self.resolution.itemData(i) != NETWORK_FIXED_RESOLUTION:
                self.resolution.model().item(i).setEnabled(False)
        self.resolution.setToolTip(
            "Über WLAN liefert der Scanner fest 300 dpi.\n"
            "Der Parameterblock ist noch nicht vollständig dekodiert\n"
            "(siehe panelbeater), andere Werte sind noch nicht möglich."
        )
        form.addRow("Auflösung", self.resolution)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(
            self, "Zielordner wählen", self.outdir.text() or str("~"))
        if d:
            self.outdir.setText(d)

    def result_profile(self) -> Profile:
        self.profile.name = self.name.text().strip() or "Profil"
        self.profile.output_dir = self.outdir.text().strip() or "~/Documents/Scans"
        self.profile.duplex = self.duplex.isChecked()
        self.profile.resolution = self.resolution.currentData()
        return self.profile
