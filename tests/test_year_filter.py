import os
import sys
import tempfile
import shutil
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEMP_ROOT = None  # carpeta temporal del sistema

from PyQt6.QtWidgets import QApplication

from database.db_manager import DatabaseManager
from ui.folder_dock import FolderListDock


class YearFilterTests(unittest.TestCase):
    def test_all_years_listed(self):
        self._app = QApplication.instance() or QApplication([])
        tmp = Path(tempfile.mkdtemp(dir=TEMP_ROOT))
        try:
            db = DatabaseManager(tmp / "c.db")
            years = [str(y) for y in range(1971, 2027)] + ["198?", "19??"]
            with db.connection() as conn:
                for i, y in enumerate(years):
                    conn.execute(
                        "INSERT INTO games (rom_name, title, year, manufacturer, driver) "
                        "VALUES (?, ?, ?, 'X', 'd')", (f"r{i}", f"G{i}", y))
            dock = FolderListDock(db)
            root = next(dock.tree.topLevelItem(i) for i in range(dock.tree.topLevelItemCount())
                        if dock.tree.topLevelItem(i).text(0) == "Year")
            shown = {root.child(i).text(0) for i in range(root.childCount())}
            self.assertEqual(shown, set(years))
            self.assertIn("1971", shown)
            self.assertIn("1985", shown)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
