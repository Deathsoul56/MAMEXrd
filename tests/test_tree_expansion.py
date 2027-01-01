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

from PyQt6.QtTest import QTest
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


class ExpandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        with self.db.connection() as conn:
            for rom, title, parent in [
                ("kof2002", "KOF 2002", None), ("kf10thep", "KOF 10th", "kof2002"),
                ("kof2003", "KOF 2003", None), ("kf2k3upl", "KOF 2004", "kof2003"),
                ("sf2", "Street Fighter II", None), ("sf2ce", "SF2 CE", "sf2"),
            ]:
                conn.execute(
                    "INSERT INTO games (rom_name, title, year, manufacturer, driver, has_rom, is_clone, parent_rom)"
                    " VALUES (?, ?, '2002', 'X', 'd.cpp', 1, ?, ?)",
                    (rom, title, 1 if parent else 0, parent),
                )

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

    def _is_expanded(self, window, rom):
        view, model = window.table_view, window.table_model
        for row, node in enumerate(model._root_nodes):
            if node.game["rom_name"] == rom:
                return view.isExpanded(model.index(row, 0))
        self.fail(f"{rom} not found")

    def test_expansion_persists_across_restart(self):
        w = self._window()
        w.show()
        view, model = w.table_view, w.table_model
        for row, node in enumerate(model._root_nodes):
            if node.game["rom_name"] in ("kof2002", "sf2"):
                view.expand(model.index(row, 0))
        view.collapse(model.index(
            [n.game["rom_name"] for n in model._root_nodes].index("sf2"), 0))
        w.close()

        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            self.assertEqual(ConfigManager().get_expanded_roms(), ["kof2002"])

        w2 = self._window()
        w2.show()
        QTest.qWait(50)
        self.assertTrue(self._is_expanded(w2, "kof2002"))
        self.assertFalse(self._is_expanded(w2, "kof2003"))
        self.assertFalse(self._is_expanded(w2, "sf2"))
        w2.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
