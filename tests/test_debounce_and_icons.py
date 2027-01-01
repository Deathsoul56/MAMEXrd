import gc
from PyQt6.QtCore import QThreadPool
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
TEMP_ROOT = None  # carpeta temporal del sistema

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from core.rom_scanner import ROMScannerThread
from database.db_manager import DatabaseManager
from ui.game_table import GameTableModel, GameTableView
from ui.main_window import MainWindow
from utils.config_manager import ConfigManager
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


def game(rom, title, parent="", has_rom=0):
    return {
        "rom_name": rom,
        "title": title,
        "year": "1990",
        "manufacturer": "Test",
        "driver": "test.cpp",
        "driver_status": "good",
        "is_clone": 1 if parent else 0,
        "parent_rom": parent,
        "has_rom": has_rom,
        "is_favorite": 0,
        "play_count": 0,
    }


class Phase1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        PathHelper.invalidate_cache()
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)

    def tearDown(self):
        PathHelper.invalidate_cache()
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()
        self.temp.cleanup()

    def make_db(self, games):
        db = DatabaseManager(self.root / "test.db")
        with db.connection() as conn:
            conn.executemany(
                """INSERT INTO games
                (rom_name, title, year, manufacturer, driver, driver_status,
                 is_clone, parent_rom, has_rom, is_favorite, play_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        g["rom_name"], g["title"], g["year"], g["manufacturer"],
                        g["driver"], g["driver_status"], g["is_clone"],
                        g["parent_rom"], g["has_rom"], g["is_favorite"],
                        g["play_count"],
                    )
                    for g in games
                ],
            )
        return db

    def test_path_cache_and_invalidation(self):
        first = self.root / "first" / "mame.exe"
        second = self.root / "second" / "mame.exe"
        first.parent.mkdir()
        second.parent.mkdir()
        first.touch()
        second.touch()
        (first.parent / "snap").mkdir()
        (second.parent / "snap").mkdir()

        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            ConfigManager().set_mame_path(first)
            with patch("utils.config_manager.ConfigManager", wraps=ConfigManager) as config_cls:
                self.assertEqual(PathHelper.get_mame_executable(), first)
                self.assertEqual(PathHelper.get_mame_executable(), first)
                self.assertEqual(PathHelper.get_dir("snap"), first.parent / "snap")
                self.assertEqual(PathHelper.get_dir("snap"), first.parent / "snap")
                self.assertEqual(config_cls.call_count, 1)

            ConfigManager().set_mame_path(second)
            self.assertEqual(PathHelper.get_mame_executable(), second)
            self.assertEqual(PathHelper.get_dir("snap"), second.parent / "snap")

    def test_icons_and_expansion_survive_model_reset(self):
        model = GameTableModel([game("parent", "Parent"), game("clone", "Clone", "parent")])
        view = GameTableView()
        view.setModel(model)
        parent_index = model.index(0, 0)
        self.assertFalse(view.isExpanded(parent_index))

        view.expand(parent_index)
        self.app.processEvents()
        self.assertIn("parent", view._expanded_roms)
        model._icon_cache["parent"] = None

        model.set_games([game("parent", "Parent"), game("clone", "Clone", "parent")])
        self.app.processEvents()
        self.assertIn("parent", model._icon_cache)
        self.assertTrue(view.isExpanded(model.index(0, 0)))

        model.clear_icon_cache()
        self.assertEqual(len(model._icon_cache), 0)
        view.close()

    def test_main_window_debounces_search_and_media(self):
        games = [
            game("pacman", "Pac-Man"),
            game("pacmana", "Pac-Man Clone", "pacman"),
            game("sf2", "Street Fighter II"),
        ]
        db = self.make_db(games)
        with patch.object(PathHelper, "get_base_dir", return_value=self.root), \
             patch("ui.main_window.DatabaseManager", return_value=db), \
             patch.object(MainWindow, "_check_first_boot", lambda self: None):
            window = _loaded(MainWindow())
            window.media_dock.update_media = Mock()
            window.info_dock.update_info = Mock()

            window.search_bar.setText("pac")
            self.assertEqual(window.table_model.rowCount(), 2)
            QTest.qWait(MainWindow.SEARCH_DEBOUNCE_MS + 80)
            self.assertEqual(window.table_model.rowCount(), 1)

            window.search_bar.setText("sf2")
            window._flush_search()
            self.assertEqual(window.table_model.rowCount(), 1)
            window.search_bar.setText("")
            window._flush_search()

            pac_index = window.table_model.index(0, 0)
            sf_index = window.table_model.index(1, 0)
            window.table_view.setCurrentIndex(pac_index)
            window.table_view.setCurrentIndex(sf_index)
            self.assertEqual(window.selected_rom, "sf2")
            window.media_dock.update_media.assert_not_called()
            QTest.qWait(MainWindow.SELECTION_DEBOUNCE_MS + 100)
            window.media_dock.update_media.assert_called_once_with("sf2")
            window.info_dock.update_info.assert_called_once_with("sf2", "test.cpp")
            window.close()

    def test_scanner_batches_availability_updates(self):
        db = self.make_db([
            game("zipgame", "Zip", has_rom=0),
            game("seven", "Seven", has_rom=0),
            game("chdgame", "CHD", has_rom=1),
            game("missing", "Missing", has_rom=1),
        ])
        roms = self.root / "roms"
        roms.mkdir()
        (roms / "zipgame.zip").touch()
        (roms / "seven.7z").touch()
        (roms / "chdgame").mkdir()
        (roms / "ignored.txt").touch()

        scanner = ROMScannerThread(db)
        with patch.object(PathHelper, "get_dir", return_value=roms):
            scanner.run()

        states = {
            g["rom_name"]: g["has_rom"]
            for g in db.get_all_games()
        }
        self.assertEqual(states, {"zipgame": 1, "seven": 1, "chdgame": 1, "missing": 0})


if __name__ == "__main__":
    unittest.main(verbosity=2)
