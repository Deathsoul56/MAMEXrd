import gc
from PyQt6.QtCore import QThreadPool
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEMP_ROOT = None  # carpeta temporal del sistema

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QHeaderView

from database.db_manager import DatabaseManager
from ui.game_table import GameTableModel, GameTableView
from ui.main_window import MainWindow
from ui.styles import apply_theme, DEFAULT_THEME_ID
from utils.config_manager import ConfigManager
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class ColumnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        self.game = {
            "rom_name": "multi",
            "title": "Multi Region (USA, Japan)",
            "year": "1990",
            "manufacturer": "Test",
            "driver": "test.cpp",
            "driver_status": "good",
            "is_clone": 1,
            "parent_rom": "parent",
            "has_rom": 1,
        }

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def test_region_column_data_and_alignment(self):
        model = GameTableModel([self.game])
        self.assertEqual(model.columnCount(), 12)
        self.assertEqual(model.COLUMNS[4], "Region")
        index = model.index(0, 4)
        self.assertEqual(model.data(index), "USA / Japan")
        self.assertEqual(model.data(model.index(0, 5)), "test.cpp")
        self.assertEqual(model.data(model.index(0, 6)), "Yes")
        self.assertEqual(model.data(model.index(0, 7)), "")  # Verified: aún sin verificar
        self.assertEqual(model.data(model.index(0, 8)), "parent")

        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        self.assertEqual(model.data(model.index(0, 1), Qt.ItemDataRole.TextAlignmentRole), left)
        self.assertEqual(model.data(model.index(0, 4), Qt.ItemDataRole.TextAlignmentRole), left)
        self.assertEqual(model.data(model.index(0, 2), Qt.ItemDataRole.TextAlignmentRole), Qt.AlignmentFlag.AlignCenter)
        self.assertEqual(model.data(model.index(0, 6), Qt.ItemDataRole.TextAlignmentRole), Qt.AlignmentFlag.AlignCenter)
        self.assertEqual(model.data(model.index(0, 7), Qt.ItemDataRole.TextAlignmentRole), Qt.AlignmentFlag.AlignCenter)
        self.assertEqual(model.headerData(4, Qt.Orientation.Horizontal), "Region")
        self.assertEqual(
            model.headerData(6, Qt.Orientation.Horizontal, Qt.ItemDataRole.TextAlignmentRole),
            Qt.AlignmentFlag.AlignCenter,
        )

    def test_guides_render_after_resize(self):
        model = GameTableModel([self.game])
        view = GameTableView()
        view.setModel(model)
        view.resize(1000, 400)
        view.setColumnWidth(0, 333)
        view.show()
        QTest.qWait(80)
        image = view.grab().toImage()
        self.assertFalse(image.isNull())
        self.assertEqual(view.columnWidth(0), 333)
        view.horizontalScrollBar().setValue(50)
        QTest.qWait(30)
        self.assertFalse(view.grab().toImage().isNull())
        view.close()

    def test_main_window_columns_are_interactive_and_persistent(self):
        with self.db.connection() as conn:
            conn.execute("""
                INSERT INTO games (rom_name, title, year, manufacturer, driver, has_rom)
                VALUES ('multi', 'Multi Region (USA, Japan)', '1990', 'Test', 'test.cpp', 1)
            """)

        with patch.object(PathHelper, "get_base_dir", return_value=self.root), \
             patch.object(PathHelper, "get_dir", side_effect=lambda name: self.root / name), \
             patch("ui.main_window.DatabaseManager", return_value=self.db), \
             patch.object(MainWindow, "_check_first_boot", lambda self: None):
            window = _loaded(MainWindow())
            header = window.table_view.header()
            self.assertEqual(header.sectionResizeMode(0), QHeaderView.ResizeMode.Interactive)
            self.assertTrue(header.stretchLastSection())
            self.assertEqual(window.table_model.columnCount(), 12)
            self.assertEqual(window.table_model.data(window.table_model.index(0, 4)), "USA / Japan")
            window.table_view.setColumnWidth(0, 333)
            window.close()

            config = ConfigManager()
            widths = config.get_table_column_widths()
            self.assertEqual(len(widths), 12)
            self.assertEqual(widths[0], 333)

            restored = _loaded(MainWindow())
            self.assertEqual(restored.table_view.columnWidth(0), 333)
            restored.close()

    def test_layout_saved_before_the_verified_column_is_migrated(self):
        old_widths = [301, 95, 60, 135, 105, 150, 100, 90, 60, 130, 80]
        with patch.object(PathHelper, "get_base_dir", return_value=self.root), \
             patch.object(PathHelper, "get_dir", side_effect=lambda name: self.root / name), \
             patch("ui.main_window.DatabaseManager", return_value=self.db), \
             patch.object(MainWindow, "_check_first_boot", lambda self: None):
            config = ConfigManager()
            config.set_table_column_widths(old_widths)
            config.set_hidden_columns([4, 6, 8, 9, 10])  # antes: 6 = ROM, 8-10 = estad\u00edsticas
            window = _loaded(MainWindow())
            view = window.table_view
            widths = view.column_widths()
            self.assertEqual(len(widths), 12)
            self.assertEqual(widths[0], 301)
            self.assertEqual(widths[6], 100)  # ROM conserva su ancho
            self.assertEqual(widths[7], GameTableModel.VERIFIED_DEFAULT_WIDTH)
            self.assertEqual(widths[8], 90)  # Clone of
            self.assertEqual(view.hidden_columns, [4, 6, 9, 10, 11])
            self.assertFalse(view.isColumnHidden(7))
            self.assertFalse(view.isColumnHidden(8))
            window.close()

    def test_verified_column_colors_and_sorting(self):
        model = GameTableModel([
            {"rom_name": "g", "title": "G", "has_rom": 1, "verify_status": "good"},
            {"rom_name": "b", "title": "B", "has_rom": 1, "verify_status": "bad"},
            {"rom_name": "n", "title": "N", "has_rom": 1},
        ])
        colors = {}
        for row in range(3):
            rom = model.data(model.index(row, 1))
            color = model.data(model.index(row, 7), Qt.ItemDataRole.ForegroundRole)
            colors[rom] = color.name() if color else None
        self.assertEqual(colors["n"], None)
        self.assertEqual(colors["g"], "#10b981")
        self.assertNotEqual(colors["b"], colors["g"])
        model.sort(7, Qt.SortOrder.AscendingOrder)
        self.assertEqual([model.data(model.index(r, 1)) for r in range(3)], ["n", "b", "g"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

