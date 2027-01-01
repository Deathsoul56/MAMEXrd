import gc
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QProcess, QThreadPool
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from core.mame_runner import MAMERunner
from core.rom_verifier import RomVerifyThread
from core.screen_info import ScreenInfoThread, clean_bytes_to_text
from database.db_manager import DatabaseManager
from ui.game_settings_dialog import GameSettingsDialog
from ui.main_window import MainWindow
from ui.styles import DEFAULT_THEME_ID, apply_theme
from utils.config_manager import ConfigManager
from utils.i18n import tr
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


class ConfigSharedWriteTests(unittest.TestCase):
    def test_stale_instance_does_not_erase_other_instances_keys(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base = Path(tmp)
            (base / "elsewhere").mkdir()
            mame = base / "elsewhere" / "mame.exe"
            mame.write_text("x")
            with patch.object(PathHelper, "get_base_dir", return_value=base):
                window_cfg = ConfigManager()
                dialog_cfg = ConfigManager()
                dialog_cfg.set_mame_path(mame)
                window_cfg.set_last_category("all", "")
                window_cfg.set_hide_clones(True)
                fresh = ConfigManager()
                self.assertEqual(fresh.get_mame_path(), mame)
                self.assertTrue(fresh.get_hide_clones())
            PathHelper.invalidate_cache()


class RunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_second_launch_is_refused_while_mame_runs(self):
        runner = MAMERunner()
        errors = []
        runner.error.connect(errors.append)
        with patch.object(runner.process, "state", return_value=QProcess.ProcessState.Running), \
                patch.object(runner.process, "start") as start:
            self.assertFalse(runner.launch_game("pacman"))
        start.assert_not_called()
        self.assertEqual(len(errors), 1)
        self.assertIn("already running", errors[0])


class ScreenInfoTests(unittest.TestCase):
    def test_clean_bytes_handles_nulls_and_utf16(self):
        self.assertEqual(clean_bytes_to_text(b"a\x00b"), "ab")
        self.assertEqual(clean_bytes_to_text("hola".encode("utf-16")), "hola")
        self.assertEqual(clean_bytes_to_text(b""), "")

    def test_thread_emits_result_off_the_calling_thread(self):
        QApplication.instance() or QApplication([])
        info = {"width": 384, "height": 224, "rotate": 0}
        received = []
        with patch("core.screen_info.get_screen_display_info", return_value=info):
            thread = ScreenInfoThread("kof98")
            thread.info_ready.connect(received.append)
            thread.start_detached()
            for _ in range(100):
                if received:
                    break
                QTest.qWait(20)
        self.assertEqual(received, [info])

    def test_cancel_flag_is_public(self):
        thread = RomVerifyThread(db_manager=None)
        self.assertFalse(thread.was_cancelled)
        thread.cancel()
        self.assertTrue(thread.was_cancelled)

    def test_tr_falls_back_to_key(self):
        self.assertEqual(tr("dialog.title"), "MAME Options (Core)")
        self.assertEqual(tr("does.not.exist"), "does.not.exist")


class GameSettingsDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_view_row_appears_after_background_detection(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            info = {"width": 384, "height": 224, "rotate": 0}
            with patch.object(PathHelper, "get_base_dir", return_value=root), \
                    patch.object(PathHelper, "get_mame_executable", return_value=None), \
                    patch("core.screen_info.get_screen_display_info", return_value=info):
                dialog = GameSettingsDialog("kof98")
                self.assertNotIn("view0", dialog._rows)  # aún no hay datos: no se guarda nada de esa fila
                for _ in range(100):
                    if "view0" in dialog._rows:
                        break
                    QTest.qWait(20)
                self.assertIn("view0", dialog._rows)
                buttons = dialog._rows["view0"][2].button_group.buttons()
                values = [b.property("ini_value") for b in buttons]
                self.assertIn("Screen 0 Pixel Aspect (12:7)", values)
                self.assertIn("Screen 0 Standard (4:3)", values)
                dialog.close()

    def test_closing_before_detection_finishes_does_not_crash(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            with patch.object(PathHelper, "get_base_dir", return_value=root), \
                    patch.object(PathHelper, "get_mame_executable", return_value=None):
                dialog = GameSettingsDialog("kof98")
                dialog.close()
                dialog.deleteLater()
                QTest.qWait(200)


class PlayCountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        with self.db.connection() as conn:
            conn.execute("INSERT INTO games (rom_name, title, has_rom) VALUES ('alpha', 'Alpha', 1)")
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

    def test_count_is_only_incremented_once_mame_has_started(self):
        window = _loaded(MainWindow())
        window.selected_rom = "alpha"
        with patch.object(window.mame_runner, "launch_game", return_value=False):
            window._on_launch_game()
        self.assertEqual(self.db.get_game("alpha")["play_count"], 0)
        window.mame_runner.last_rom = "alpha"
        with patch.object(window, "showMinimized"):
            window._on_mame_started()
        self.assertEqual(self.db.get_game("alpha")["play_count"], 1)
        window.close()

    def test_cancelled_verification_is_reported_as_cancelled(self):
        window = _loaded(MainWindow())
        window.verify_thread = RomVerifyThread(self.db)
        window.verify_thread.cancel()
        window._on_verify_failed("Verification was cancelled. Partial results were kept.")
        self.assertIn("cancelled", window.statusbar.currentMessage())
        window.close()


if __name__ == "__main__":
    unittest.main()
