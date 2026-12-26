from pathlib import Path
from typing import Set

from PyQt6.QtWidgets import QDialog, QLabel, QPushButton, QVBoxLayout


class FavoritesConflictDialog(QDialog):
    """Permite resolver diferencias sin elegir una fuente automáticamente."""

    def __init__(
        self,
        app_roms: Set[str],
        file_roms: Set[str],
        favorites_path: Path,
        parent=None,
    ):
        super().__init__(parent)
        self.choice = "later"
        self.setWindowTitle("Favorites Conflict")
        self.setMinimumWidth(540)
        self.setModal(True)

        layout = QVBoxLayout(self)
        title = QLabel("Different favorites lists were found")
        title.setStyleSheet("font-weight: bold; font-size: 14px;")
        layout.addWidget(title)

        description = QLabel(
            "The editable file and the list currently stored in MAMEXrd do not match.\n"
            "Choose which version you want to keep.\n\n"
            f"MAMEXrd list: {len(app_roms)} games\n"
            f"Favorites.ini: {len(file_roms)} games\n\n"
            f"File: {favorites_path}"
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        combine_button = QPushButton("Combine Both Lists (Recommended)")
        combine_button.setDefault(True)
        combine_button.clicked.connect(lambda: self._choose("merge"))
        layout.addWidget(combine_button)

        file_button = QPushButton("Use Favorites.ini")
        file_button.clicked.connect(lambda: self._choose("file"))
        layout.addWidget(file_button)

        app_button = QPushButton("Keep MAMEXrd List")
        app_button.clicked.connect(lambda: self._choose("app"))
        layout.addWidget(app_button)

        later_button = QPushButton("Decide Later")
        later_button.clicked.connect(self.reject)
        layout.addWidget(later_button)

        backup_note = QLabel(
            "Before applying a resolution, both versions will be backed up next to "
            "Favorites.ini. 'Decide Later' leaves both sources untouched."
        )
        backup_note.setWordWrap(True)
        backup_note.setStyleSheet("color: #94a3b8;")
        layout.addWidget(backup_note)

    def _choose(self, choice: str):
        self.choice = choice
        self.accept()
