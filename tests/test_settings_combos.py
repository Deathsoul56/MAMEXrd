import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from ui.settings_dialog import MAMESettingsDialog
from ui.styles import apply_theme, DEFAULT_THEME_ID
from utils.path_helper import PathHelper


class ComboTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        (self.root / "mame.ini").write_text("video  d3d\nsamplerate  32000\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def _dialog(self):
        exe = self.root / "mame.exe"
        with patch.object(PathHelper, "get_mame_executable", classmethod(lambda cls: exe)), \
             patch.object(PathHelper, "get_base_dir", return_value=self.root):
            return MAMESettingsDialog()

    def test_combos_are_not_editable(self):
        dialog = self._dialog()
        combos = [w for kind, w, *_ in dialog._widgets.values() if kind == "combo"]
        self.assertGreater(len(combos), 5)
        self.assertTrue(all(not combo.isEditable() for combo in combos))
        dialog.close()

    def test_existing_unlisted_value_is_kept(self):
        dialog = self._dialog()
        rate = dialog._widgets["mame.ini:samplerate"][1]
        self.assertEqual(rate.currentText(), "32000")
        dialog._widgets["mame.ini:video"][1].setCurrentText("d3d")
        dialog.close()

    def test_typing_a_letter_jumps_to_option(self):
        dialog = self._dialog()
        dialog.show()
        video = dialog._widgets["mame.ini:video"][1]
        video.setFocus()
        self.assertEqual(video.currentText(), "d3d")
        QTest.keyClicks(video, "g")
        self.assertEqual(video.currentText(), "gdi")
        dialog.close()

        other = self._dialog()
        other.show()
        combo = other._widgets["mame.ini:video"][1]
        combo.setFocus()
        QTest.keyClicks(combo, "o")
        self.assertEqual(combo.currentText(), "opengl")
        other.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
