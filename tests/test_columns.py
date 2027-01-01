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


class ColumnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=TEMP_ROOT)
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
        self.temp.cleanup()

    def test_region_column_data_and_alignment(self):
        model = GameTableModel([self.game])
        self.assertEqual(model.columnCount(), 11)
        self.assertEqual(model.COLUMNS[4], "Region")
        index = model.index(0, 4)
        self.assertEqual(model.data(index), "USA / Japan")
        self.assertEqual(model.data(model.index(0, 5)), "test.cpp")
        self.assertEqual(model.data(model.index(0, 6)), "Yes")
        self.assertEqual(model.data(model.index(0, 7)), "parent")

        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        self.assertEqual(model.data(model.index(0, 1), Qt.ItemDataRole.TextAlignmentRole), left)
        self.assertEqual(model.data(model.index(0, 4), Qt.ItemDataRole.TextAlignmentRole), left)
        self.assertEqual(model.data(model.index(0, 2), Qt.ItemDataRole.TextAlignmentRole), Qt.AlignmentFlag.AlignCenter)
        self.assertEqual(model.data(model.index(0, 6), Qt.ItemDataRole.TextAlignmentRole), Qt.AlignmentFlag.AlignCenter)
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
            window = MainWindow()
            header = window.table_view.header()
            self.assertEqual(header.sectionResizeMode(0), QHeaderView.ResizeMode.Interactive)
            self.assertTrue(header.stretchLastSection())
            self.assertEqual(window.table_model.columnCount(), 11)
            self.assertEqual(window.table_model.data(window.table_model.index(0, 4)), "USA / Japan")
            window.table_view.setColumnWidth(0, 333)
            window.close()

            config = ConfigManager()
            widths = config.get_table_column_widths()
            self.assertEqual(len(widths), 11)
            self.assertEqual(widths[0], 333)

            restored = MainWindow()
            self.assertEqual(restored.table_view.columnWidth(0), 333)
            restored.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

