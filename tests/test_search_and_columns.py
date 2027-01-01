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

from PyQt6.QtWidgets import QApplication

from database.db_manager import DatabaseManager
from ui.main_window import MainWindow
from ui.styles import apply_theme, DEFAULT_THEME_ID
from utils.config_manager import ConfigManager
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class SearchColumnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        with self.db.connection() as conn:
            for rom, title in [("metalslug", "Metal Slug"), ("sf2", "Street Fighter II")]:
                conn.execute(
                    "INSERT INTO games (rom_name, title, year, manufacturer, driver, has_rom) "
                    "VALUES (?, ?, '1991', 'X', 'd.cpp', 1)", (rom, title))
            conn.execute("INSERT INTO games (rom_name, title, year, manufacturer, driver) "
                         "VALUES ('old', 'Old', 'Desconocido', 'Desconocido', 'd')")

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def _window(self):
        with patch.object(PathHelper, "get_base_dir", return_value=self.root), \
             patch.object(PathHelper, "get_dir", side_effect=lambda n: self.root / n), \
             patch("ui.main_window.DatabaseManager", return_value=self.db), \
             patch.object(MainWindow, "_check_first_boot", lambda self: None):
            return _loaded(MainWindow())

    def test_clear_button(self):
        w = self._window()
        w.show()
        action = w._search_clear_action
        self.assertFalse(action.isVisible())
        self.assertFalse(action.icon().isNull())
        w.search_bar.setText("metal")
        self.assertTrue(action.isVisible())
        w._flush_search()
        self.assertEqual(w.table_model.rowCount(), 1)
        action.trigger()
        self.assertEqual(w.search_bar.text(), "")
        self.assertFalse(action.isVisible())
        self.assertGreater(w.table_model.rowCount(), 1)
        w.close()

    def test_columns_toggle_and_persist(self):
        w = self._window()
        w.show()
        view = w.table_view
        w.table_view.setColumnWidth(3, 222)
        view.set_column_hidden(0, True)  # Description no se puede ocultar
        self.assertFalse(view.isColumnHidden(0))
        view.set_column_hidden(4, True)
        view.set_column_hidden(7, True)
        self.assertEqual(view.hidden_columns, [4, 7, 9, 10, 11])
        w.close()

        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            cfg = ConfigManager()
            self.assertEqual(cfg.get_hidden_columns(), [4, 7, 9, 10, 11])
            self.assertEqual(len(cfg.get_table_column_widths()), 12)
            self.assertTrue(all(width >= 45 for width in cfg.get_table_column_widths()))

        w2 = self._window()
        w2.show()
        self.assertEqual(w2.table_view.hidden_columns, [4, 7, 9, 10, 11])
        self.assertEqual(w2.table_view.columnWidth(3), 222)
        w2.table_view.set_column_hidden(4, False)
        self.assertFalse(w2.table_view.isColumnHidden(4))
        self.assertGreaterEqual(w2.table_view.columnWidth(4), 45)
        w2.close()

    def test_header_menu_excludes_description(self):
        w = self._window()
        from PyQt6.QtWidgets import QMenu
        captured = {}
        with patch.object(QMenu, "exec", lambda self, *a, **k: captured.setdefault(
                "labels", [a.text() for a in self.actions()])):
            w.table_view._show_header_menu(w.table_view.header().rect().center())
        self.assertNotIn("Description", captured["labels"])
        self.assertEqual(captured["labels"][0], "Name")
        self.assertEqual(len(captured["labels"]), 10)
        self.assertNotIn("Plays", captured["labels"])
        w.close()

    def test_unknown_migration(self):
        with self.db.connection() as conn:
            self.db.init_db()
            row = conn.execute("SELECT year, manufacturer FROM games WHERE rom_name='old'").fetchone()
        self.assertEqual((row["year"], row["manufacturer"]), ("Unknown", "Unknown"))
        self.assertNotIn("Unknown", self.db.get_years())
        self.assertNotIn("Unknown", self.db.get_manufacturers())


if __name__ == "__main__":
    unittest.main(verbosity=2)
