import gc
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import Qt, QThreadPool
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from core.game_loader import GameLoadTask, load_games
from database.db_manager import DatabaseManager
from ui.game_table import GameTableModel
from ui.main_window import MainWindow
from ui.styles import DEFAULT_THEME_ID, apply_theme
from utils.game_regions import REGION_DEFINITIONS, get_regions_for_title
from utils.path_helper import PathHelper


def _reference_regions(title: str) -> set:
    """Algoritmo original (recorre todas las definiciones por cada segmento)."""
    regions = set()
    for match in re.finditer(r"\(([^()]*)\)", title or ""):
        for segment in re.split(r"[,/+]", match.group(1)):
            value = segment.strip().casefold()
            if not value:
                continue
            for code, _, aliases in REGION_DEFINITIONS:
                if any(value == alias or value.startswith(f"{alias} ") for alias in aliases):
                    regions.add(code)
                    break
    if not regions:
        regions.add("other")
    return regions


class RegionCacheTests(unittest.TestCase):
    TITLES = (
        "Pac-Man (Midway)",
        "Street Fighter II (World 910522)",
        "Street Fighter II (USA 910522)",
        "Final Fight (Japan, set 1)",
        "Metal Slug (Europe/Asia)",
        "Some Game (World, Japan + USA)",
        "Some Game (Japan rev. A) (USA rev. B)",
        "Plain Title",
        "Bad (",
        "Empty ()",
        "Spaces (  world  ,   )",
        "",
    )

    def test_matches_the_reference_algorithm(self):
        for title in self.TITLES:
            with self.subTest(title=title):
                self.assertEqual(set(get_regions_for_title(title)), _reference_regions(title))

    def test_every_alias_matches_the_reference(self):
        for _, _, aliases in REGION_DEFINITIONS:
            for alias in aliases:
                for title in (f"X ({alias})", f"X ({alias} rev. 2)", f"X ({alias}x)"):
                    with self.subTest(title=title):
                        self.assertEqual(set(get_regions_for_title(title)), _reference_regions(title))

    def test_result_is_immutable_and_cached(self):
        first = get_regions_for_title("Pac-Man (Japan)")
        self.assertIsInstance(first, frozenset)
        self.assertIs(get_regions_for_title("Pac-Man (Japan)"), first)
        self.assertEqual(get_regions_for_title(None), frozenset({"other"}))


class TableModelPerformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def make_games(self):
        def game(rom, title, parent=""):
            return {"rom_name": rom, "title": title, "parent_rom": parent, "has_rom": 1,
                    "driver_status": "good", "is_favorite": 0}
        return [
            game("zeta", "Zeta"), game("zeta1", "Zeta 1", "zeta"), game("zeta2", "Zeta 2", "zeta"),
            game("alpha", "Alpha"), game("alpha1", "Alpha 1", "alpha"),
            game("mid", "Mid"),
            game("orphan", "Orphan", "missing_parent"),
        ]

    def test_rows_match_sibling_positions_after_sorting(self):
        model = GameTableModel()
        model.set_games(self.make_games())
        for column in (0, 1):
            for order in (Qt.SortOrder.AscendingOrder, Qt.SortOrder.DescendingOrder):
                model.sort(column, order)
                stack = [(None, model._root_nodes)]
                while stack:
                    _, nodes = stack.pop()
                    for position, node in enumerate(nodes):
                        self.assertEqual(node.row, position)
                        index = model.createIndex(node.row, 0, node)
                        self.assertEqual(model.parent(index).internalPointer(),
                                         node.parent if node.parent is not None else None)
                        stack.append((node, node.children))

    def test_flat_games_follow_tree_order(self):
        model = GameTableModel()
        model.set_games(self.make_games())
        flat = [g["rom_name"] for g in model.flat_games()]
        self.assertEqual(len(flat), 7)
        for parent, clones in (("zeta", ["zeta1", "zeta2"]), ("alpha", ["alpha1"])):
            at = flat.index(parent)
            self.assertEqual(sorted(flat[at + 1:at + 1 + len(clones)]), clones)

    def test_icon_cache_is_bounded_and_keeps_recent_entries(self):
        model = GameTableModel()
        limit = model.ICON_CACHE_LIMIT
        for i in range(limit + 50):
            model._icon_cache.put(f"rom{i}", None)
        self.assertEqual(len(model._icon_cache), limit)
        self.assertNotIn("rom0", model._icon_cache)
        self.assertIn(f"rom{limit + 49}", model._icon_cache)


class AsyncLoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        with self.db.connection() as conn:
            conn.execute("INSERT INTO games (rom_name, title, has_rom) VALUES ('alpha', 'Alpha (Japan)', 1)")
            conn.execute("INSERT INTO games (rom_name, title, has_rom) VALUES ('beta', 'Beta (USA)', 1)")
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
        gc.collect()
        self.temp.cleanup()

    def test_load_games_adds_regions(self):
        games = {g["rom_name"]: g for g in load_games(self.db)}
        self.assertEqual(games["alpha"]["_regions"], frozenset({"japan"}))
        self.assertEqual(games["beta"]["_regions"], frozenset({"usa"}))

    def test_loader_reports_failures(self):
        failures, loaded = [], []
        with patch.object(self.db, "get_all_games", side_effect=RuntimeError("boom")):
            task = GameLoadTask(self.db, 3)
            task.signals.failed.connect(lambda gen, msg: failures.append((gen, msg)))
            task.signals.loaded.connect(lambda gen, games: loaded.append(gen))
            task.run()
        self.assertEqual(failures, [(3, "boom")])
        self.assertEqual(loaded, [])

    def test_window_loads_games_in_the_background(self):
        window = MainWindow()
        self.assertTrue(window._games_loading)
        self.assertEqual(window.all_games, [])
        self.assertTrue(window.wait_for_games())
        self.assertEqual({g["rom_name"] for g in window.all_games}, {"alpha", "beta"})
        self.assertEqual(set(window._games_by_rom), {"alpha", "beta"})
        self.assertEqual(len(window.table_model.flat_games()), 2)
        window.close()

    def test_stale_generation_is_ignored(self):
        window = MainWindow()
        self.assertTrue(window.wait_for_games())
        before = list(window.all_games)
        window._on_games_loaded(window._load_generation - 1, [])
        self.assertEqual(window.all_games, before)
        window.close()

    def test_failed_load_clears_loading_flag(self):
        window = MainWindow()
        self.assertTrue(window.wait_for_games())
        window._games_loading = True
        window._on_games_load_failed(window._load_generation, "boom")
        self.assertFalse(window._games_loading)
        self.assertIn("boom", window.statusbar.currentMessage())
        window.close()

    def test_favorite_toggle_is_applied_in_memory(self):
        window = MainWindow()
        self.assertTrue(window.wait_for_games())
        with patch.object(window, "_load_games") as reload_games:
            window._on_toggle_favorite("alpha", True)
        reload_games.assert_not_called()
        self.assertEqual(window._games_by_rom["alpha"]["is_favorite"], 1)
        self.assertEqual(self.db.get_game("alpha")["is_favorite"], 1)
        window.close()

    def test_favorite_toggle_while_loading_reloads(self):
        window = MainWindow()
        self.assertTrue(window.wait_for_games())
        window._games_loading = True
        with patch.object(window, "_load_games") as reload_games:
            window._on_toggle_favorite("alpha", True)
        reload_games.assert_called_once()
        window._games_loading = False
        window.close()

    def test_catalog_presence_check_does_not_need_loaded_games(self):
        self.assertTrue(self.db.has_games())


if __name__ == "__main__":
    unittest.main()
