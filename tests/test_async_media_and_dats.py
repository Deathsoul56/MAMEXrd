import gc
from PyQt6.QtCore import QThreadPool
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
TEMP_ROOT = None  # carpeta temporal del sistema

from PyQt6.QtCore import QSize
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from core.dat_parser import DATIndexTask, DATParser
from database.db_manager import DatabaseManager
from ui.game_table import GameTableModel
from ui.media_dock import InfoDockWidget, MediaDockWidget
from ui.main_window import MainWindow
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class Phase2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        PathHelper.invalidate_cache()
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")

    def tearDown(self):
        PathHelper.invalidate_cache()
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def wait_until(self, predicate, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            QTest.qWait(10)
        self.fail("Timeout esperando una operación asíncrona")

    def make_dat(self, filename, roms, text):
        path = self.root / filename
        path.write_text(
            f"$info={','.join(roms)}\n$bio\n{text}\n$end\n",
            encoding="utf-8",
        )
        return path

    def make_image(self, folder, rom, color):
        directory = self.root / folder
        directory.mkdir(exist_ok=True)
        path = directory / f"{rom}.png"
        image = QImage(96, 64, QImage.Format.Format_RGBA8888)
        image.fill(QColor(color))
        self.assertTrue(image.save(str(path)))
        return path

    def test_connection_context_closes_on_success_and_error(self):
        connections = []
        real_connect = sqlite3.connect

        def tracking_connect(*args, **kwargs):
            connection = real_connect(*args, **kwargs)
            connections.append(connection)
            return connection

        with patch("database.db_manager.sqlite3.connect", side_effect=tracking_connect):
            db = DatabaseManager(self.root / "closing.db")
            db.get_all_games()
            db.create_custom_folder("Test")
            with self.assertRaises(RuntimeError):
                with db.connection():
                    raise RuntimeError("Forzar rollback y cierre")

        self.assertGreaterEqual(len(connections), 4)
        for connection in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")

    def test_dat_index_is_persistent_and_invalidated_by_signature(self):
        path = self.make_dat("history.dat", ["pacman", "pacmana"], "History text")
        results = []
        task = DATIndexTask(self.db, "history.dat", path)
        task.signals.finished.connect(results.append)
        task.signals.failed.connect(results.append)
        task.run()
        self.assertEqual(results[-1]["count"], 2)
        self.assertIn("History text", self.db.get_dat_info("history.dat", "pacman"))

        with patch.object(DATParser, "parse_file", wraps=DATParser.parse_file) as parse_mock:
            cached_task = DATIndexTask(self.db, "history.dat", path)
            cached_task.signals.finished.connect(results.append)
            cached_task.run()
            self.assertEqual(results[-1]["count"], -1)
            parse_mock.assert_not_called()

        self.make_dat("history.dat", ["pacman", "pacmana", "sf2"], "Updated history")
        changed_task = DATIndexTask(self.db, "history.dat", path)
        changed_task.signals.finished.connect(results.append)
        changed_task.run()
        self.assertEqual(results[-1]["count"], 3)
        self.assertIn("Updated history", self.db.get_dat_info("history.dat", "sf2"))

    def test_info_dock_indexes_in_background_and_loads_active_tab(self):
        self.make_dat("history.dat", ["pacman"], "Background history")
        self.make_dat("mameinfo.dat", ["pacman"], "Background MAME info")

        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            dock = InfoDockWidget(db_manager=self.db)
            dock.update_info("pacman", "pacman.cpp")
            self.wait_until(lambda: len(dock._dat_ready) == 2)
            self.assertIn("Background history", dock.history_text.toPlainText())
            self.assertEqual(dock.mameinfo_text.toPlainText(), "")

            dock.tabs.setCurrentIndex(1)
            self.assertIn("Background MAME info", dock.mameinfo_text.toPlainText())
            dock.tabs.setCurrentIndex(2)
            self.assertIn("pacman.cpp", dock.driver_text.toPlainText())
            dock.close()

    def test_media_loads_only_visible_tab_asynchronously(self):
        self.make_image("titles", "pacman", "#ff0000")
        self.make_image("snap", "pacman", "#00ff00")

        with patch.object(PathHelper, "get_dir", side_effect=lambda name: self.root / name), \
             patch("core.image_loader.load_scaled_image", wraps=__import__(
                 "core.image_loader", fromlist=["load_scaled_image"]
             ).load_scaled_image) as load_mock:
            dock = MediaDockWidget()
            dock.resize(500, 350)
            dock.show()
            dock.update_media("pacman")
            self.wait_until(lambda: dock.title_label.source_image is not None)
            self.assertTrue(dock.title_label.source_image.width() <= dock.title_label.width())
            self.assertIsNone(dock.snap_label.source_image)
            self.assertTrue(all(call.args[0].parent.name == "titles" for call in load_mock.call_args_list))

            dock.tabs.setCurrentIndex(1)
            self.wait_until(lambda: dock.snap_label.source_image is not None)
            loaded_folders = {call.args[0].parent.name for call in load_mock.call_args_list}
            self.assertEqual(loaded_folders, {"titles", "snap"})
            self.assertIsNone(dock.flyer_label.source_image)
            dock.close()

    def test_main_window_selection_integrates_async_media_and_dat(self):
        self.make_image("titles", "pacman", "#336699")
        self.make_dat("history.dat", ["pacman"], "Integrated history")
        with self.db.connection() as conn:
            conn.execute("""
                INSERT INTO games
                (rom_name, title, year, manufacturer, driver, driver_status, has_rom)
                VALUES ('pacman', 'Pac-Man', '1980', 'Namco', 'pacman.cpp', 'good', 1)
            """)

        with patch.object(PathHelper, "get_base_dir", return_value=self.root), \
             patch.object(PathHelper, "get_dir", side_effect=lambda name: self.root / name), \
             patch("ui.main_window.DatabaseManager", return_value=self.db), \
             patch.object(MainWindow, "_check_first_boot", lambda self: None):
            window = _loaded(MainWindow())
            window.show()
            window.table_view.setCurrentIndex(window.table_model.index(0, 0))
            self.wait_until(lambda: window.media_dock.title_label.source_image is not None)
            self.wait_until(lambda: "Integrated history" in window.info_dock.history_text.toPlainText())
            self.assertEqual(window.selected_rom, "pacman")
            window.close()

    def test_media_cache_bounds_entries_and_bytes(self):
        dock = MediaDockWidget()
        dock._cache.max_items = 3
        for index in range(6):
            dock._cache.put(("missing", str(index), 10, 10), None)
        self.assertEqual(len(dock._cache), 3)

        dock._cache.max_bytes = 100
        image = QImage(20, 20, QImage.Format.Format_RGBA8888)
        large_key = ("large", "game", 20, 20)
        self.assertFalse(dock._cache.put(large_key, image))
        self.assertNotIn(large_key, dock._cache)
        self.assertEqual(len(dock._cache), 3)
        dock.close()

    def test_stale_media_result_does_not_replace_current_image(self):
        dock = MediaDockWidget()
        label = dock.title_label
        current = QImage(10, 10, QImage.Format.Format_RGBA8888)
        current.fill(QColor("#00ff00"))
        stale = QImage(10, 10, QImage.Format.Format_RGBA8888)
        stale.fill(QColor("#ff0000"))
        label.current_rom = "new"
        label.request_id = 20
        label.set_image(current)

        class DummyTask:
            pass

        task = DummyTask()
        task.target_size = QSize(10, 10)
        dock._on_image_loaded({
            "task": task,
            "request_id": 10,
            "label_index": 0,
            "rom_name": "old",
            "image": stale,
        })
        self.assertEqual(label.source_image, current)
        dock.close()

    def test_icons_load_async_and_missing_icons_are_cached(self):
        self.make_image("icons", "pacman", "#123456")
        game = {
            "rom_name": "pacman", "title": "Pac-Man", "year": "1980",
            "manufacturer": "Namco", "driver": "pacman.cpp", "driver_status": "good",
            "is_clone": 0, "parent_rom": "", "has_rom": 1,
        }

        with patch.object(PathHelper, "get_dir", return_value=self.root / "icons"), \
             patch.object(PathHelper, "get_mame_executable", return_value=None), \
             patch.object(PathHelper, "get_base_dir", return_value=self.root):
            model = GameTableModel([game])
            initial_icon = model._get_game_icon("pacman", has_rom=True)
            initial_key = initial_icon.pixmap(42, 24).cacheKey()
            self.assertIn("pacman", model._icon_pending)
            self.wait_until(lambda: "pacman" not in model._icon_pending)
            final_key = model._icon_cache["pacman"].pixmap(42, 24).cacheKey()
            self.assertNotEqual(initial_key, final_key)

            model._get_game_icon("missing", has_rom=False)
            self.wait_until(lambda: "missing" not in model._icon_pending)
            self.assertIn("missing", model._icon_cache)
            model._get_game_icon("missing", has_rom=False)
            self.assertNotIn("missing", model._icon_pending)


if __name__ == "__main__":
    unittest.main(verbosity=2)
