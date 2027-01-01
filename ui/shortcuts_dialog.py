from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget, QHeaderView,
)

from core.search_query import SYNTAX_HELP

# (atajo, descripciÃ³n). Se verifica en las pruebas que cada atajo exista en la ventana principal.
SHORTCUTS = (
    ("F5", "Audit / scan the roms/ folder"),
    ("F6", "Verify ROMs with MAME (-verifyroms)"),
    ("Enter", "Play the selected game"),
    ("Double-click", "Play the game"),
    ("Ctrl+F", "Focus the search bar"),
    ("Double-click search bar", "Open the list of advanced filters"),
    ("Ctrl+H", "Hide / show clones"),
    ("Ctrl+G", "Switch between the list and the snapshot grid"),
    ("Ctrl+1", "Show / hide the Folder List"),
    ("Ctrl+2", "Show / hide the media panels"),
    ("F1", "Show this help"),
    ("Ctrl+Q", "Exit"),
)


class ShortcutsDialog(QDialog):
    """Ayuda con los atajos de teclado y la sintaxis de bÃºsqueda."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts & Search Syntax")
        self.resize(560, 520)

        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)

        table = QTableWidget(len(SHORTCUTS), 2)
        table.setHorizontalHeaderLabels(["Shortcut", "Action"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        for row, (keys, action) in enumerate(SHORTCUTS):
            table.setItem(row, 0, QTableWidgetItem(keys))
            table.setItem(row, 1, QTableWidgetItem(action))
        tabs.addTab(table, "Shortcuts")

        syntax = QPlainTextEdit(SYNTAX_HELP)
        syntax.setReadOnly(True)
        tabs.addTab(syntax, "Search syntax")

        tip = QLabel("Tip: hover over the search bar, or double-click it for a list of filters.")
        tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(tip)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
