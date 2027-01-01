import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtGui import QColor, QPalette, QStandardItem, QStandardItemModel
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QTextEdit, QTreeView

from ui.styles import apply_theme, DEFAULT_THEME_ID


class ThemeRenderTests(unittest.TestCase):
    """Las vistas de texto deben pintarse con el color Base del tema (sin blanco sobre blanco)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def test_views_use_theme_base_color(self):
        self.assertTrue(self.app.styleSheet())
        base = self.app.palette().color(QPalette.ColorRole.Base).name()

        view = QTreeView()
        model = QStandardItemModel()
        model.appendRow(QStandardItem("Pac-Man"))
        view.setModel(model)
        view.resize(400, 300)
        view.show()
        QTest.qWait(80)
        self.assertEqual(QColor(view.grab().toImage().pixel(20, 280)).name(), base)
        view.close()

        editor = QTextEdit()
        editor.setPlainText("History")
        editor.resize(300, 200)
        editor.show()
        QTest.qWait(80)
        self.assertEqual(QColor(editor.grab().toImage().pixel(280, 180)).name(), base)
        editor.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
