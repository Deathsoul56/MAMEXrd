import gc
from PyQt6.QtCore import QThreadPool
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEMP_ROOT = None  # carpeta temporal del sistema

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from core import library
from database.db_manager import DatabaseManager
from ui.folder_dock import FolderListDock
from ui.main_window import MainWindow
from utils.game_regions import get_regions_for_title
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class FolderFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def insert_game(self, rom, title, has_rom=1):
        with self.db.connection() as conn:
            conn.execute("""
                INSERT INTO games (rom_name, title, has_rom, driver_status)
                VALUES (?, ?, ?, 'good')
            """, (rom, title, has_rom))

    def test_region_detection(self):
        cases = {
            "10-Yard Fight (World, set 1)": {"world"},
            "Street Fighter II (USA 930911)": {"usa"},
            "Game (Europe, Australia)": {"europe", "australia"},
            "Game (Japan, USA)": {"japan", "usa"},
            "Aero Fighters (World / USA + Canada / Korea)": {"world", "usa", "canada", "korea"},
            "Game (Korea)": {"korea"},
            "Game (China)": {"china"},
            "Game (USSR)": {"russia"},
            "Game (rev 1)": {"other"},
            "Game Without Tags": {"other"},
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(get_regions_for_title(title), expected)

    def test_folder_keyboard_and_single_selection_signal(self):
        dock = FolderListDock(self.db)
        events = []
        dock.category_selected.connect(lambda kind, value: events.append((kind, value)))
        dock.tree.setCurrentItem(dock.tree.topLevelItem(0))
        events.clear()

        QTest.keyClick(dock.tree, Qt.Key.Key_Down)
        self.assertEqual(events[-1], ("available", "1"))
        QTest.keyClick(dock.tree, Qt.Key.Key_Down)
        self.assertEqual(events[-1], ("available", "playable"))
        QTest.keyClick(dock.tree, Qt.Key.Key_Down)
        self.assertEqual(events[-1], ("available", "0"))

        events.clear()
        dock.select_category("region", "usa")
        self.assertEqual(events, [("region", "usa")])
        self.assertEqual(dock.tree.currentItem().text(0), "USA")
        dock.close()

    def test_filter_labels_and_region_filter(self):
        state = SimpleNamespace(all_games=[
            {"title": "Pac-Man (USA)", "has_rom": 1},
            {"title": "Street Fighter (Japan)", "has_rom": 1},
            {"title": "Unknown", "has_rom": 0},
        ])
        self.assertEqual(len(MainWindow._get_category_games(state, "region", "usa")), 1)
        self.assertEqual(len(MainWindow._get_category_games(state, "region", "other")), 1)
        labels = {
            ("all", ""): "All",
            ("available", "1"): "Available",
            ("available", "0"): "Unavailable",
            ("favorite", "1"): "Favorites",
            ("status", "good"): "Working",
            ("status", "preliminary"): "Not Working",
            ("clone", "0"): "Originals",
            ("clone", "1"): "Clones",
            ("region", "usa"): "USA",
            ("region", "europe"): "Europe",
        }
        for (kind, value), expected in labels.items():
            self.assertEqual(library.category_label(kind, value), expected)

    def test_main_window_keyboard_region_and_status(self):
        self.insert_game("pacman", "Pac-Man (USA)", 1)
        self.insert_game("sf2", "Street Fighter II (Japan)", 1)
        self.insert_game("unknown", "Unknown Game", 0)

        with patch.object(PathHelper, "get_base_dir", return_value=self.root), \
             patch.object(PathHelper, "get_dir", side_effect=lambda name: self.root / name), \
             patch("ui.main_window.DatabaseManager", return_value=self.db), \
             patch.object(MainWindow, "_check_first_boot", lambda self: None):
            window = _loaded(MainWindow())
            self.assertIn("'All'", window.status_count_lbl.text())

            window.folder_dock.select_category("available", "1")
            self.assertEqual(window.table_model.rowCount(), 2)
            self.assertIn("'Available'", window.status_count_lbl.text())
            self.assertNotIn("'1'", window.status_count_lbl.text())

            window.folder_dock.select_category("region", "usa")
            self.assertEqual(window.table_model.rowCount(), 1)
            self.assertIn("'USA'", window.status_count_lbl.text())

            window.folder_dock.tree.setCurrentItem(window.folder_dock.tree.topLevelItem(0))
            QTest.keyClick(window.folder_dock.tree, Qt.Key.Key_Down)
            self.assertEqual(window.current_filter_type, "available")
            self.assertEqual(window.current_filter_value, "1")
            self.assertEqual(window.table_model.rowCount(), 2)
            self.assertIn("'Available'", window.status_count_lbl.text())
            window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
