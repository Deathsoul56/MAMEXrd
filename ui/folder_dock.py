from PyQt6.QtWidgets import (
    QDockWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
    QPushButton, QInputDialog, QMessageBox
)
from PyQt6.QtCore import pyqtSignal, Qt
from typing import Optional
from core import library
from database.db_manager import DatabaseManager

class FolderListDock(QDockWidget):
    """
    Panel acoplable lateral izquierdo 'Folder List' (Réplica exacta de Legacy/Pantalla Inicio.png).
    Permite filtrar los juegos por categorías, fabricantes, años, estados y favoritos.
    """
    category_selected = pyqtSignal(str, str)  # (tipo_filtro, valor_filtro)

    def __init__(self, db_manager: DatabaseManager, parent=None):
        super().__init__("Folder List", parent)
        self.setObjectName("FolderListDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)

        self.db_manager = db_manager
        self._init_ui()

    def _init_ui(self):
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        # currentItemChanged cubre tanto el clic como las flechas del teclado.
        self.tree.currentItemChanged.connect(self._on_current_item_changed)

        self.new_folder_btn = QPushButton("+ New Folder")
        self.new_folder_btn.clicked.connect(self._on_new_folder_clicked)

        self.reload_tree()

        layout.addWidget(self.tree)
        layout.addWidget(self.new_folder_btn)
        self.setWidget(container)

    def _on_new_folder_clicked(self):
        """Crea una nueva carpeta personalizada vacía desde el Folder List."""
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if not ok or not name.strip():
            return
        if not self.db_manager.create_custom_folder(name.strip()):
            QMessageBox.warning(self, "New Folder", "Invalid folder name.")
            return
        self.reload_tree()

    @staticmethod
    def _make_item(text: str, filter_type: str, filter_value: str) -> QTreeWidgetItem:
        item = QTreeWidgetItem([text])
        item.setData(0, Qt.ItemDataRole.UserRole, (filter_type, filter_value))
        return item

    def _add_categories(self, categories, parent: Optional[QTreeWidgetItem] = None):
        for category in categories:
            item = self._make_item(category.text, category.type, category.value)
            if parent is None:
                self.tree.addTopLevelItem(item)
            else:
                parent.addChild(item)

    def _add_group(self, text: str, group: str, categories) -> None:
        """Rama expandible con sus categorías hijas."""
        root = self._make_item(text, "root", group)
        self._add_categories(categories, root)
        self.tree.addTopLevelItem(root)

    def reload_tree(self):
        """Puebla dinámicamente el árbol de categorías con datos de la BD."""
        self.tree.clear()

        self._add_categories(library.MAIN_CATEGORIES)
        self._add_group("Manufacturer", "manufacturer", [
            library.Category(m, "manufacturer", m, m) for m in self.db_manager.get_manufacturers()
        ])
        self._add_group("Year", "year", [
            library.Category(y, "year", y, y) for y in self.db_manager.get_years()
        ])
        self._add_group("Region", "region", library.region_categories())
        self._add_categories(library.STATUS_CATEGORIES)
        self._add_categories(
            c for c in library.USAGE_CATEGORIES if c.value not in library.DISABLED_USAGE_FOLDERS
        )
        self._add_group("ROM Verification", "verify", library.VERIFY_CATEGORIES)
        self._add_group("Custom Folders", "custom_folder", [
            library.Category(name, "custom_folder", name, name) for name in self.db_manager.get_custom_folders()
        ])

        self.tree.collapseAll()

    def _on_current_item_changed(self, current: QTreeWidgetItem, previous: QTreeWidgetItem):
        if current is None:
            return
        data = current.data(0, Qt.ItemDataRole.UserRole)
        if data:
            filter_type, filter_value = data
            if filter_type != "root":
                self.category_selected.emit(filter_type, filter_value)

    def select_category(self, filter_type: str, filter_value: str):
        """Selecciona visualmente la categoría indicada (restauración de la última sesión al abrir)."""
        def _search(item: QTreeWidgetItem) -> Optional[QTreeWidgetItem]:
            if item.data(0, Qt.ItemDataRole.UserRole) == (filter_type, filter_value):
                return item
            for i in range(item.childCount()):
                found = _search(item.child(i))
                if found:
                    return found
            return None

        for i in range(self.tree.topLevelItemCount()):
            found = _search(self.tree.topLevelItem(i))
            if found:
                if found.parent():
                    found.parent().setExpanded(True)
                # setCurrentItem emite currentItemChanged y aplica el filtro una vez.
                self.tree.setCurrentItem(found)
                return
