from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QLineEdit, QMenu

from core.search_query import FILTER_SUGGESTIONS


class SearchLineEdit(QLineEdit):
    """Barra de búsqueda que, con doble clic, despliega la lista de filtros avanzados."""

    def build_filter_menu(self) -> QMenu:
        menu = QMenu(self)
        header = QAction("Advanced filters", menu)
        header.setEnabled(False)
        menu.addAction(header)
        menu.addSeparator()
        for field_name, description, values in FILTER_SUGGESTIONS:
            label = f"{field_name}:   {description}"
            if values:
                submenu = menu.addMenu(label)
                for value in values:
                    action = submenu.addAction(f"{field_name}:{value}")
                    action.triggered.connect(
                        lambda _checked=False, t=f"{field_name}:{value}": self.insert_term(t, complete=True)
                    )
            else:
                action = menu.addAction(label)
                action.triggered.connect(
                    lambda _checked=False, t=f"{field_name}:": self.insert_term(t, complete=False)
                )
        return menu

    def insert_term(self, term: str, complete: bool) -> None:
        """Añade un filtro al final del texto; si falta el valor deja el cursor listo para escribirlo."""
        text = self.text()
        if text and not text.endswith(" "):
            text += " "
        self.setText(text + term + (" " if complete else ""))
        self.setFocus()
        self.setCursorPosition(len(self.text()))

    def show_filter_menu(self) -> None:
        self.build_filter_menu().exec(self.mapToGlobal(QPoint(0, self.height())))

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.show_filter_menu()
            return
        super().mouseDoubleClickEvent(event)
