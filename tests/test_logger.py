import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import logger as app_logger
from utils.path_helper import PathHelper


class LoggerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        root_logger = logging.getLogger("mamexrd")
        self._old_handlers = list(root_logger.handlers)
        self._old_configured = getattr(root_logger, "_mamexrd_configured", False)
        for handler in self._old_handlers:
            root_logger.removeHandler(handler)
        root_logger._mamexrd_configured = False

    def tearDown(self):
        root_logger = logging.getLogger("mamexrd")
        for handler in list(root_logger.handlers):
            handler.close()
            root_logger.removeHandler(handler)
        for handler in self._old_handlers:
            root_logger.addHandler(handler)
        root_logger._mamexrd_configured = self._old_configured
        app_logger.set_crash_callback(None)
        self.temp.cleanup()

    def test_log_file_is_created_next_to_the_app_and_rotates(self):
        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            logger = app_logger.setup_logging()
            logger.info("hello from the test")
            for handler in logger.handlers:
                handler.flush()
            log_file = self.root / "logs" / "mamexrd.log"
            self.assertEqual(app_logger.get_log_path(), log_file)
            self.assertIn("hello from the test", log_file.read_text(encoding="utf-8"))
            rotating = [h for h in logger.handlers if hasattr(h, "maxBytes")][0]
            self.assertEqual(rotating.maxBytes, app_logger.MAX_BYTES)
            self.assertEqual(rotating.backupCount, app_logger.BACKUP_COUNT)

    def test_setup_is_idempotent(self):
        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            first = app_logger.setup_logging()
            count = len(first.handlers)
            second = app_logger.setup_logging()
        self.assertIs(first, second)
        self.assertEqual(len(second.handlers), count)

    def test_falls_back_to_temp_when_folder_is_not_writable(self):
        blocker = self.root / "logs"
        blocker.write_text("a file where the folder should be", encoding="utf-8")
        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            app_logger.setup_logging()
        path = app_logger.get_log_path()
        self.assertIsNotNone(path)
        self.assertNotEqual(path.parent, blocker)
        self.assertIn("mamexrd-logs", str(path))

    def test_unhandled_exception_is_logged_and_reported(self):
        received = []
        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            logger = app_logger.setup_logging()
            app_logger.set_crash_callback(received.append)
            try:
                raise ValueError("boom")
            except ValueError:
                app_logger._handle_exception(*sys.exc_info())
            for handler in logger.handlers:
                handler.flush()
            text = (self.root / "logs" / "mamexrd.log").read_text(encoding="utf-8")
        self.assertIn("Unhandled exception", text)
        self.assertIn("ValueError: boom", text)
        self.assertEqual(len(received), 1)
        self.assertIn("boom", received[0])

    def test_failing_crash_callback_does_not_raise(self):
        def broken(_details):
            raise RuntimeError("dialog failed")

        app_logger.set_crash_callback(broken)
        try:
            raise ValueError("x")
        except ValueError:
            app_logger._handle_exception(*sys.exc_info())  # no debe propagar


if __name__ == "__main__":
    unittest.main(verbosity=2)
