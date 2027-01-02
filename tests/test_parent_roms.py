import gc
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import Qt, QThreadPool
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from core import library
from core.rom_scanner import ROMScannerThread
from core.rom_verifier import RomVerifyThread
from core.search_query import parse_query
from database.db_manager import DatabaseManager
from ui.folder_dock import FolderListDock
from ui.game_table import GameTableModel
from ui.main_window import MainWindow
from ui.styles import DEFAULT_THEME_ID, apply_theme
from utils.game_state import is_playable
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


def scan(db, roms_dir):
    with patch.object(PathHelper, "get_dir", side_effect=lambda n: roms_dir if n == "roms" else roms_dir.parent / n):
        thread = ROMScannerThread(db)
        thread.run()


class ParentRomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.roms = self.root / "roms"
        self.roms.mkdir()
        self.db = DatabaseManager(self.root / "cache.db")
        with self.db.connection() as conn:
            rows = [
                ("1941", "1941", 0, None),
                ("1941j", "1941 (Japan)", 1, "1941"),
                ("1941u", "1941 (USA)", 1, "1941"),
                ("1942", "1942", 0, None),
                ("1942a", "1942 (Rev A)", 1, "1942"),   # el padre no está en roms/
                ("orphan", "Orphan Clone", 1, "missing_parent"),
            ]
            for rom, title, clone, parent in rows:
                conn.execute(
                    "INSERT INTO games (rom_name, title, year, manufacturer, driver, is_clone, parent_rom, has_rom) "
                    "VALUES (?, ?, '1990', 'X', 'd', ?, ?, 0)", (rom, title, clone, parent))
        (self.roms / "1941.zip").touch()

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def _flags(self):
        with self.db.connection() as conn:
            return {r["rom_name"]: (r["has_rom"], r["rom_via_parent"], r["verify_status"])
                    for r in conn.execute("SELECT * FROM games")}

    def test_scan_only_sees_files_and_never_guesses_parent_clones(self):
        scan(self.db, self.roms)
        flags = self._flags()
        self.assertEqual(flags["1941"][:2], (1, 0))
        for rom in ("1941j", "1941u", "1942", "1942a", "orphan"):
            self.assertEqual(flags[rom][:2], (0, 0), rom)

    def _verify(self, listed):
        """Ejecuta la verificación con un 'mame' falso que solo lista los nombres de `listed`."""
        script = (
            "import sys\n"
            f"listed = {sorted(listed)!r}\n"
            "for name in sys.argv[1:]:\n"
            "    if name in listed:\n"
            "        print(f'romset {name} is good')\n"
        )
        thread = RomVerifyThread(self.db, command=[sys.executable, "-c", script], working_dir=self.root)
        thread.run()

    def test_scan_then_verification_makes_listed_clones_playable(self):
        scan(self.db, self.roms)
        self.assertEqual(self.db.get_verify_candidates(), ["1941", "1941j", "1941u"])  # 1942a: sin zip del padre
        self._verify({"1941", "1941j"})
        flags = self._flags()
        self.assertEqual(flags["1941"], (1, 0, "good"))
        self.assertEqual(flags["1941j"], (0, 1, "good"))
        self.assertEqual(flags["1941u"], (0, 0, None))  # MAME no lo lista: no arranca

    def test_a_later_pass_drops_clones_mame_stopped_listing(self):
        scan(self.db, self.roms)
        self._verify({"1941", "1941j", "1941u"})
        scan(self.db, self.roms)  # el escaneo conserva los veredictos hasta que MAME confirme de nuevo
        self.assertEqual(self._flags()["1941u"], (0, 1, "good"))
        self._verify({"1941", "1941j"})
        self.assertEqual(self._flags()["1941u"], (0, 0, None))

    def test_own_zip_wins_over_parent(self):
        (self.roms / "1941j.zip").touch()
        scan(self.db, self.roms)
        self.assertEqual(self._flags()["1941j"][:2], (1, 0))

    def test_verification_decides_and_the_scan_keeps_its_verdict(self):
        scan(self.db, self.roms)
        self.db.set_verify_results({"1941j": "bad", "1941u": "good", "1941": "good"})
        flags = self._flags()
        self.assertEqual(flags["1941j"], (0, 0, "bad"))
        self.assertEqual(flags["1941u"], (0, 1, "good"))
        self.assertEqual(flags["1941"], (1, 0, "good"))
        scan(self.db, self.roms)
        flags = self._flags()
        self.assertEqual(flags["1941j"], (0, 0, "bad"))
        self.assertEqual(flags["1941u"], (0, 1, "good"))

    def test_verdict_only_flags_clones_whose_parent_zip_exists(self):
        scan(self.db, self.roms)
        self.db.set_verify_results({"1942a": "bestavailable", "1942": "good", "1941u": "good"})
        flags = self._flags()
        self.assertEqual(flags["1942a"], (0, 0, "bestavailable"))  # el padre no está en roms/
        self.assertEqual(flags["1942"][:2], (0, 0))                # un juego sin archivo no es un clon con padre
        self.assertEqual(flags["1941u"], (0, 1, "good"))

    def test_rescan_drops_parent_flag_and_verification_when_parent_disappears(self):
        scan(self.db, self.roms)
        self.db.set_verify_results({"1941u": "good"})
        (self.roms / "1941.zip").unlink()
        scan(self.db, self.roms)
        self.assertEqual(self._flags()["1941u"], (0, 0, None))

    def test_is_playable(self):
        self.assertTrue(is_playable({"has_rom": 1}))
        self.assertTrue(is_playable({"has_rom": 0, "rom_via_parent": 1}))
        self.assertFalse(is_playable({"has_rom": 0, "rom_via_parent": 0}))
        self.assertFalse(is_playable({}))

    def test_table_shows_parent_clones_as_playable(self):
        model = GameTableModel([
            {"rom_name": "own", "title": "Own", "has_rom": 1},
            {"rom_name": "viaparent", "title": "Via", "has_rom": 0, "rom_via_parent": 1},
            {"rom_name": "verified", "title": "Ver", "has_rom": 0, "rom_via_parent": 1, "verify_status": "good"},
            {"rom_name": "none", "title": "None", "has_rom": 0},
        ])
        shown, color = {}, {}
        for row in range(model.rowCount()):
            rom = model.data(model.index(row, 1))
            shown[rom] = (model.data(model.index(row, 6)), model.data(model.index(row, 7)))
            color[rom] = model.data(model.index(row, 6), Qt.ItemDataRole.ForegroundRole).name()
        self.assertEqual(shown, {"own": ("Yes", ""), "viaparent": ("Yes", ""), "verified": ("Yes", "Good"), "none": ("No", "")})
        self.assertEqual(color["viaparent"], QColor("#10b981").name())  # verde, como un juego disponible
        self.assertEqual(color["none"], QColor("#ef4444").name())
        model.sort(6, Qt.SortOrder.DescendingOrder)
        self.assertEqual(model.data(model.index(model.rowCount() - 1, 1)), "none")

    def test_search_playable_versus_available(self):
        games = [
            {"rom_name": "own", "title": "Own", "has_rom": 1},
            {"rom_name": "viaparent", "title": "Via", "has_rom": 0, "rom_via_parent": 1},
            {"rom_name": "none", "title": "None", "has_rom": 0},
        ]
        names = lambda q: [g["rom_name"] for g in parse_query(q).filter(games)]
        self.assertEqual(names("available:yes"), ["own"])
        self.assertEqual(names("playable:yes"), ["own", "viaparent"])
        self.assertEqual(names("playable:no"), ["none"])

    def test_folder_is_listed_right_below_available(self):
        dock = FolderListDock(self.db)
        labels = [dock.tree.topLevelItem(i).text(0) for i in range(5)]
        self.assertEqual(labels[1:4], ["Available Arcades", "Available Arcades (With Clones)", "Unavailable Arcades"])
        dock.close()


class ParentRomWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        with self.db.connection() as conn:
            for rom, clone, parent, own, via in (
                ("p", 0, None, 1, 0), ("c", 1, "p", 0, 1), ("x", 0, None, 0, 0),
            ):
                conn.execute(
                    "INSERT INTO games (rom_name, title, year, manufacturer, driver, is_clone, parent_rom, has_rom, rom_via_parent) "
                    "VALUES (?, ?, '1990', 'X', 'd', ?, ?, ?, ?)", (rom, rom.upper(), clone, parent, own, via))
        for patcher in (
            patch.object(PathHelper, "get_base_dir", return_value=self.root),
            patch.object(PathHelper, "get_dir", side_effect=lambda n: self.root / n),
            patch("ui.main_window.DatabaseManager", return_value=self.db),
            patch.object(MainWindow, "_check_first_boot", lambda self: None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        QTest.qWait(50)
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def test_category_contents(self):
        window = _loaded(MainWindow())
        roms = lambda kind, value: sorted(g["rom_name"] for g in window._get_category_games(kind, value))
        self.assertEqual(roms("available", "1"), ["p"])
        self.assertEqual(roms("available", "playable"), ["c", "p"])
        self.assertEqual(roms("available", "0"), ["x"])
        self.assertEqual(library.category_label("available", "playable"), "Available (With Clones)")
        window.close()

    def test_new_rom_shows_its_available_icon_after_the_first_scan(self):
        window = _loaded(MainWindow())
        model = window.table_model
        row = next(r for r in range(model.rowCount()) if model.data(model.index(r, 1)) == "x")

        def square_color() -> str:
            icon = model.data(model.index(row, 0), Qt.ItemDataRole.DecorationRole)
            return icon.pixmap(icon.availableSizes()[0]).toImage().pixelColor(7, 12).name()

        self.assertEqual(square_color(), "#6b7280")  # sin archivo: gris
        with self.db.connection() as conn:
            conn.execute("UPDATE games SET has_rom = 1 WHERE rom_name = 'x'")
        window._on_audit_finished(1)
        square_color()  # la tabla se repinta con los datos viejos mientras la carga sigue en curso
        self.assertTrue(window.wait_for_games())
        QTest.qWait(50)
        row = next(r for r in range(model.rowCount()) if model.data(model.index(r, 1)) == "x")
        self.assertNotEqual(square_color(), "#6b7280")
        window.close()

    def test_scan_does_not_start_verification(self):
        window = _loaded(MainWindow())
        with patch.object(window, "_start_verification") as start:
            window._on_audit_finished(1)
        start.assert_not_called()
        self.assertIn("F6", window.statusbar.currentMessage())
        window.close()

    def test_f6_starts_verification_and_f6_again_cancels_it(self):
        window = _loaded(MainWindow())
        with patch.object(window, "_start_verification") as start:
            window._on_verify_roms()
        start.assert_called_once()
        running = MagicMock()
        running.isRunning.return_value = True
        window.verify_thread = running
        window._on_verify_roms()
        running.cancel.assert_called_once()
        window.close()

    def test_f5_while_verifying_is_refused_and_does_not_cancel(self):
        window = _loaded(MainWindow())
        running = MagicMock()
        running.isRunning.return_value = True
        window.verify_thread = running
        window._on_audit_roms()
        running.cancel.assert_not_called()
        self.assertIsNone(window.scan_thread)
        self.assertIn("F6", window.statusbar.currentMessage())
        window.close()

    def test_f6_while_scanning_is_refused(self):
        window = _loaded(MainWindow())
        scanning = MagicMock()
        scanning.isRunning.return_value = True
        window.scan_thread = scanning
        with patch.object(window, "_start_verification") as start:
            window._on_verify_roms()
        start.assert_not_called()
        window.close()

    def test_verification_with_nothing_to_verify_points_to_f5(self):
        window = _loaded(MainWindow())
        window._on_verify_finished({"good": 0, "bestavailable": 0, "bad": 0})
        self.assertIn("F5", window.statusbar.currentMessage())
        window._on_verify_finished({"good": 2, "bestavailable": 1, "bad": 0})
        self.assertIn("2 good", window.statusbar.currentMessage())
        window.close()

    def test_verification_failure_is_reported_in_the_status_bar_not_a_dialog(self):
        window = _loaded(MainWindow())
        with patch("ui.main_window.QMessageBox.warning") as warning:
            window._on_verify_failed("mame.exe was not found. Configure its path first.")
        warning.assert_not_called()
        self.assertIn("mame.exe was not found", window.statusbar.currentMessage())
        window.close()


if __name__ == "__main__":
    unittest.main()
