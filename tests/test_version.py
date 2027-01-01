import os
import sys
import tempfile
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
TEMP_ROOT = None  # carpeta temporal del sistema

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from database.db_manager import DatabaseManager
from scripts import package_release as pr
from ui.about_dialog import MAMEXRD_VERSION as ABOUT_VERSION
from ui.main_window import MainWindow
from ui.styles import apply_theme, DEFAULT_THEME_ID
from utils.path_helper import PathHelper
from utils.version import MAMEXRD_VERSION


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class VersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def test_single_source(self):
        self.assertEqual(ABOUT_VERSION, MAMEXRD_VERSION)
        self.assertEqual("v" + pr.detect_version(), MAMEXRD_VERSION)
        pr.check_changelog(pr.detect_version())
        self.assertEqual(pr.version_numbers("0.3"), "0.3.0.0")
        self.assertEqual(pr.version_numbers("1.2.3"), "1.2.3.0")
        self.assertIn("--product-version=0.3.0.0", pr.build_command("0.3"))
        with self.assertRaises(SystemExit):
            pr.check_changelog("99.9")

    def test_release_notes_and_tag_check(self):
        notes = pr.release_notes(pr.detect_version())
        self.assertTrue(notes.startswith("-"))
        self.assertNotIn("## v", notes)
        pr.check_tag("v" + pr.detect_version(), pr.detect_version())
        with self.assertRaises(SystemExit):
            pr.check_tag("v99.9", pr.detect_version())

    def test_window_title_has_app_and_mame_version(self):
        mame = Path(sys.executable)  # falso "mame" que imprime una versión
        tmp = Path(tempfile.mkdtemp(dir=TEMP_ROOT))
        try:
            db = DatabaseManager(tmp / "c.db")
            with patch.object(PathHelper, "get_base_dir", return_value=tmp), \
                 patch.object(PathHelper, "get_mame_executable", classmethod(lambda cls: mame)), \
                 patch.object(PathHelper, "get_dir", side_effect=lambda n: tmp / n), \
                 patch("ui.main_window.DatabaseManager", return_value=db), \
                 patch.object(MainWindow, "_catalog_needs_import", lambda self=None: False), \
                 patch.object(MainWindow, "_check_first_boot", lambda self: None), \
                 patch.object(MainWindow, "MAME_VERSION_ARGS", ("-c", "print('0.289 (mame0289)')")):
                w = _loaded(MainWindow())
                self.assertEqual(w.windowTitle(), f"MAMEXrd {MAMEXRD_VERSION}")
                for _ in range(60):
                    QTest.qWait(100)
                    if " - MAME " in w.windowTitle():
                        break
                print(w.windowTitle())
                self.assertTrue(w.windowTitle().startswith(f"MAMEXrd {MAMEXRD_VERSION} - MAME 0."))
                w.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

