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

from core.favorites_file import (
    FAVORITES_FILE_HASH_KEY,
    FavoritesFormatError,
    read_favorites_file,
    write_favorites_file,
)
from core.favorites_sync import FavoritesSyncManager
from database.db_manager import DatabaseManager
from ui.main_window import MainWindow
from utils.config_manager import ConfigManager
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class FavoritesSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        self.path = self.root / "folders" / "Favorites.ini"
        self.sync = FavoritesSyncManager(self.db, self.path)
        with self.db.connection() as conn:
            conn.executemany(
                "INSERT INTO games (rom_name, title) VALUES (?, ?)",
                [("pacman", "Pac-Man"), ("sf2", "Street Fighter II"), ("garou", "Garou")],
            )

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def seed_app_favorite(self, rom="pacman"):
        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            self.db.set_favorite(rom, True)

    def test_read_write_standard_plain_and_utf16(self):
        write_favorites_file(self.path, {"PacMan", "sf2"})
        roms, _ = read_favorites_file(self.path)
        self.assertEqual(roms, {"pacman", "sf2"})

        self.path.write_text("# Manual list\npacman\nsf2\n", encoding="utf-8")
        roms, _ = read_favorites_file(self.path)
        self.assertEqual(roms, {"pacman", "sf2"})

        self.path.write_bytes(
            "[ROOT_FOLDER]\r\ngarou\r\n".encode("utf-16")
        )
        roms, _ = read_favorites_file(self.path)
        self.assertEqual(roms, {"garou"})

    def test_invalid_syntax_is_rejected(self):
        self.path.parent.mkdir(parents=True)
        invalid_contents = (
            "esto no es una rom\n",
            "[ROOT_FOLDER\npacman\n",
            "[UNKNOWN]\npacman\n",
            "[ROOT_FOLDER]\n???\n",
            "[FOLDER_SETTINGS]\ntexto\n",
        )
        for content in invalid_contents:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertRaises(FavoritesFormatError):
                    read_favorites_file(self.path)

        self.path.write_text("oldrom\n", encoding="utf-8")
        self.assertEqual(read_favorites_file(self.path)[0], {"oldrom"})

    def test_invalid_file_is_backed_up_and_discarded(self):
        self.seed_app_favorite("pacman")
        invalid_content = "[ROOT_FOLDER]\ntexto no valido\n"
        self.path.write_text(invalid_content, encoding="utf-8")

        result = self.sync.sync(lambda *_: self.fail("Un archivo inválido no es un conflicto"))
        self.assertEqual(result, "invalid_discarded")
        self.assertEqual(self.db.get_favorite_roms(), {"pacman"})
        self.assertEqual(read_favorites_file(self.path)[0], {"pacman"})
        invalid_path = self.path.with_name("Favorites.invalid.ini")
        self.assertEqual(invalid_path.read_text(encoding="utf-8"), invalid_content)

    def test_initial_import_preserves_unknown_roms(self):
        write_favorites_file(self.path, {"pacman", "oldrom"})
        result = self.sync.sync(lambda *_: self.fail("No debe preguntar en la importación inicial"))
        self.assertEqual(result, "imported")
        self.assertEqual(self.db.get_favorite_roms(), {"pacman", "oldrom"})
        self.assertEqual(read_favorites_file(self.path)[0], {"pacman", "oldrom"})
        favorite_games = self.db.get_all_games(favorite_only=True)
        self.assertEqual([game["rom_name"] for game in favorite_games], ["pacman"])
        self.assertIsNotNone(self.db.get_metadata(FAVORITES_FILE_HASH_KEY))

    def test_merge_creates_backups_of_both_sources(self):
        self.seed_app_favorite("pacman")
        write_favorites_file(self.path, {"sf2"})
        calls = []

        def resolve(app, file):
            calls.append((app, file))
            return "merge"

        result = self.sync.sync(resolve)
        self.assertEqual(result, "merged")
        self.assertEqual(calls, [({"pacman"}, {"sf2"})])
        self.assertEqual(self.db.get_favorite_roms(), {"pacman", "sf2"})
        self.assertEqual(read_favorites_file(self.path)[0], {"pacman", "sf2"})
        self.assertEqual(read_favorites_file(self.path.with_name("Favorites.backup.ini"))[0], {"sf2"})
        self.assertEqual(
            read_favorites_file(self.path.with_name("Favorites.mamexrd-backup.ini"))[0],
            {"pacman"},
        )

    def test_file_and_app_choices(self):
        for choice, expected in (("file", {"sf2"}), ("app", {"pacman"})):
            with self.subTest(choice=choice):
                self.db.replace_favorites({"pacman"})
                with patch.object(PathHelper, "get_base_dir", return_value=self.root):
                    self.db.export_favorites_ini()
                write_favorites_file(self.path, {"sf2"})
                result = self.sync.sync(lambda *_: choice)
                self.assertEqual(self.db.get_favorite_roms(), expected)
                self.assertEqual(read_favorites_file(self.path)[0], expected)
                self.assertIn(result, {"imported", "exported"})

    def test_decide_later_preserves_both_and_pauses_export(self):
        self.seed_app_favorite("pacman")
        write_favorites_file(self.path, {"garou"})
        result = self.sync.sync(lambda *_: "later")
        self.assertEqual(result, "deferred")
        self.assertTrue(self.db.favorites_export_paused)
        self.assertEqual(self.db.get_favorite_roms(), {"pacman"})
        self.assertEqual(read_favorites_file(self.path)[0], {"garou"})

        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            self.db.set_favorite("sf2", True)
        self.assertEqual(self.db.get_favorite_roms(), {"pacman", "sf2"})
        self.assertEqual(read_favorites_file(self.path)[0], {"garou"})

    def test_format_only_edit_does_not_prompt_or_rewrite(self):
        self.seed_app_favorite("pacman")
        self.path.write_text("pacman\n", encoding="utf-8")
        result = self.sync.sync(lambda *_: self.fail("No debe preguntar por formato"))
        self.assertEqual(result, "unchanged")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "pacman\n")

    def test_main_window_resolves_and_loads_imported_favorites(self):
        self.seed_app_favorite("pacman")
        write_favorites_file(self.path, {"sf2"})

        with patch.object(PathHelper, "get_base_dir", return_value=self.root), \
             patch.object(PathHelper, "get_dir", side_effect=lambda name: self.root / name), \
             patch("ui.main_window.DatabaseManager", return_value=self.db), \
             patch.object(MainWindow, "_check_first_boot", lambda self: None), \
             patch.object(MainWindow, "_resolve_favorites_conflict", return_value="file") as resolve_mock:
            window = _loaded(MainWindow())
            resolve_mock.assert_called_once()
            self.assertEqual(self.db.get_favorite_roms(), {"sf2"})
            window.folder_dock.select_category("favorite", "1")
            self.assertEqual(window.table_model.rowCount(), 1)
            game = window.table_model.get_game(window.table_model.index(0, 0))
            self.assertEqual(game["rom_name"], "sf2")
            window.close()

    def test_mame_path_is_relative_inside_portable_folder(self):
        mame = self.root / "mame.exe"
        mame.touch()
        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            config = ConfigManager()
            config.set_mame_path(mame)
            self.assertEqual(config.get_mame_path(), mame)
            self.assertIn("mame_binary = mame.exe", config.ini_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
