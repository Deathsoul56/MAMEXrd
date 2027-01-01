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

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from core.rom_scanner import ROMScannerThread
from database.db_manager import DatabaseManager
from ui.main_window import MainWindow
from ui.styles import apply_theme, DEFAULT_THEME_ID
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


def run_scan(db, roms_dir):
    """Ejecuta el escaneo y devuelve (resultado, errores)."""
    finished, errors = [], []
    with patch.object(PathHelper, "get_dir", side_effect=lambda n: roms_dir if n == "roms" else roms_dir.parent / n):
        thread = ROMScannerThread(db)
        thread.scan_finished.connect(finished.append)
        thread.scan_error.connect(errors.append)
        thread.run()  # síncrono: las señales directas llegan al instante
    return finished, errors


class ScannerTests(unittest.TestCase):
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
            for rom in ("pacman", "galaga", "sf2"):
                conn.execute(
                    "INSERT INTO games (rom_name, title, year, manufacturer, driver, has_rom) "
                    "VALUES (?, ?, '1980', 'X', 'd', 0)", (rom, rom.title()))

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def _has_rom(self):
        with self.db.connection() as conn:
            return {r["rom_name"] for r in conn.execute("SELECT rom_name FROM games WHERE has_rom = 1")}

    def test_successful_scan_marks_existing_roms(self):
        (self.roms / "pacman.zip").touch()
        (self.roms / "GALAGA.ZIP").touch()  # mayúsculas
        (self.roms / "sf2").mkdir()  # CHD
        finished, errors = run_scan(self.db, self.roms)
        self.assertEqual(errors, [])
        self.assertEqual(finished, [3])
        self.assertEqual(self._has_rom(), {"pacman", "galaga", "sf2"})

    def test_rescan_clears_verification_of_removed_roms(self):
        with self.db.connection() as conn:
            conn.execute("UPDATE games SET verify_status = 'good'")
        (self.roms / "pacman.zip").touch()
        finished, errors = run_scan(self.db, self.roms)
        self.assertEqual(errors, [])
        with self.db.connection() as conn:
            status = {r["rom_name"]: r["verify_status"] for r in conn.execute("SELECT rom_name, verify_status FROM games")}
        self.assertEqual(status, {"pacman": "good", "galaga": None, "sf2": None})

    def test_missing_roms_folder_reports_error_and_keeps_database(self):
        with self.db.connection() as conn:
            conn.execute("UPDATE games SET has_rom = 1 WHERE rom_name = 'pacman'")
        finished, errors = run_scan(self.db, self.root / "nope")
        self.assertEqual(finished, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("ROMs folder was not found", errors[0])
        self.assertEqual(self._has_rom(), {"pacman"})  # no se pierde el estado anterior

    def test_permission_error_is_reported(self):
        with patch("core.rom_scanner.os.scandir", side_effect=PermissionError("denied")):
            finished, errors = run_scan(self.db, self.roms)
        self.assertEqual(finished, [])
        self.assertIn("denied", errors[0])
        self.assertIn("Access", errors[0])

    def test_database_failure_rolls_back_and_reports(self):
        (self.roms / "pacman.zip").touch()
        with self.db.connection() as conn:
            conn.execute("UPDATE games SET has_rom = 1 WHERE rom_name = 'sf2'")

        real_get_connection = self.db.get_connection

        class FailingConnection:
            def __init__(self, conn):
                self._conn = conn

            def __getattr__(self, name):
                return getattr(self._conn, name)

            def __enter__(self):
                self._conn.__enter__()
                return self

            def __exit__(self, *exc):
                return self._conn.__exit__(*exc)

            def executemany(self, *args, **kwargs):
                raise RuntimeError("disk full")

        with patch.object(ROMScannerThread, "_collect_roms", return_value=({"pacman"}, 0)), \
             patch.object(self.db, "get_connection", lambda: FailingConnection(real_get_connection())):
            finished, errors = run_scan(self.db, self.roms)
        self.assertEqual(finished, [])
        self.assertEqual(len(errors), 1)
        self.assertEqual(self._has_rom(), {"sf2"})  # la transacción se revirtió

    def test_unreadable_entry_does_not_abort_scan(self):
        (self.roms / "pacman.zip").touch()

        class BadEntry:
            name = "broken.zip"

            def is_file(self):
                raise OSError("unreadable")

            def is_dir(self):
                raise OSError("unreadable")

        real_scandir = os.scandir

        class Wrapper:
            def __enter__(self_inner):
                self_inner.real = real_scandir(self.roms)
                self_inner.entries = [BadEntry()] + list(self_inner.real)
                return iter(self_inner.entries)

            def __exit__(self_inner, *exc):
                self_inner.real.close()

        with patch("core.rom_scanner.os.scandir", return_value=Wrapper()):
            finished, errors = run_scan(self.db, self.roms)
        self.assertEqual(errors, [])
        self.assertEqual(finished, [1])


class MainWindowScanErrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def test_error_closes_spinner_and_reenables_button(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            db = DatabaseManager(root / "cache.db")
            with patch.object(PathHelper, "get_base_dir", return_value=root), \
                 patch.object(PathHelper, "get_dir", side_effect=lambda n: root / n), \
                 patch("ui.main_window.DatabaseManager", return_value=db), \
                 patch.object(MainWindow, "_check_first_boot", lambda self: None):
                window = _loaded(MainWindow())
                window.show()
                with patch.object(QMessageBox, "warning") as warning:
                    window._on_audit_roms()  # no existe la carpeta roms/
                    window.scan_thread.wait(5000)
                    QTest.qWait(200)
                self.assertTrue(warning.called)
                self.assertIn("ROMs folder", warning.call_args.args[2])
                self.assertIsNone(window.loading_dialog)
                self.assertTrue(window.audit_btn.isEnabled())
                window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
