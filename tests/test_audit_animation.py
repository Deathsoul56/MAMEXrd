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
from ui.loading_dialog import LoadingDialog
from ui.styles import apply_theme, DEFAULT_THEME_ID
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class F5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        (self.root / "roms").mkdir()
        self.db = DatabaseManager(self.root / "cache.db")

    def tearDown(self):
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def _window(self):
        # Los parches deben seguir activos mientras corre el hilo de escaneo.
        for patcher in (
            patch.object(PathHelper, "get_base_dir", return_value=self.root),
            patch.object(PathHelper, "get_dir", side_effect=lambda n: self.root / n),
            patch("ui.main_window.DatabaseManager", return_value=self.db),
            patch.object(MainWindow, "_check_first_boot", lambda self: None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        return _loaded(MainWindow())

    def test_dialog_shown_min_time_and_double_f5_ignored(self):
        window = self._window()
        window.show()
        window._on_audit_roms()
        self.assertIsInstance(window.loading_dialog, LoadingDialog)
        self.assertTrue(window.loading_dialog.isVisible())
        self.assertFalse(window.audit_btn.isEnabled())
        first_thread = window.scan_thread
        window._on_audit_roms()
        self.assertIs(window.scan_thread, first_thread)
        first_thread.wait(5000)
        QTest.qWait(100)
        self.assertTrue(window.audit_btn.isEnabled())
        self.assertIsNotNone(window.loading_dialog)  # aún visible (mínimo 700 ms)
        QTest.qWait(800)
        self.assertIsNone(window.loading_dialog)
        window.close()

    def test_import_dialog_not_duplicated(self):
        window = self._window()
        existing = LoadingDialog(window, "Importing")
        window.loading_dialog = existing
        window._on_audit_roms()
        self.assertIs(window.loading_dialog, existing)
        window.scan_thread.wait(5000)
        QTest.qWait(100)
        self.assertIsNone(window.loading_dialog)
        window.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

