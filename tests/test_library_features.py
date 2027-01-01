import gc
import os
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

from database.db_manager import DatabaseManager
from ui.game_table import GameTableModel
from core.search_query import FIELD_ALIASES, FILTER_SUGGESTIONS, parse_query
from ui.main_window import MainWindow
from ui.search_bar import SearchLineEdit
from ui.shortcuts_dialog import SHORTCUTS
from ui.styles import apply_theme, DEFAULT_THEME_ID
from utils.config_manager import ConfigManager
from utils.path_helper import PathHelper


def _loaded(window):
    """La carga del catálogo es asíncrona: espera a que la tabla tenga los juegos."""
    assert window.wait_for_games(), "the game list did not load in time"
    return window


def insert(db, rom, title, parent=None, has_rom=1, **extra):
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO games (rom_name, title, year, manufacturer, driver, has_rom, is_clone, parent_rom) "
            "VALUES (?, ?, '1995', 'X', 'd.cpp', ?, ?, ?)",
            (rom, title, has_rom, 1 if parent else 0, parent))
        for key, value in extra.items():
            conn.execute(f"UPDATE games SET {key} = ? WHERE rom_name = ?", (value, rom))


class ModelFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_format_play_time(self):
        fmt = GameTableModel.format_play_time
        self.assertEqual(fmt(0), "")
        self.assertEqual(fmt(45), "45s")
        self.assertEqual(fmt(600), "10m")
        self.assertEqual(fmt(3725), "1h 02m")

    def test_rom_column_reflects_verification(self):
        model = GameTableModel([
            {"rom_name": "a", "title": "A", "has_rom": 1},
            {"rom_name": "b", "title": "B", "has_rom": 1, "verify_status": "good"},
            {"rom_name": "c", "title": "C", "has_rom": 1, "verify_status": "bestavailable"},
            {"rom_name": "d", "title": "D", "has_rom": 1, "verify_status": "bad"},
            {"rom_name": "e", "title": "E", "has_rom": 0, "verify_status": "good"},
        ])
        rows = {model.data(model.index(r, 1)): r for r in range(5)}
        rom = {name: model.data(model.index(r, 6)) for name, r in rows.items()}
        verified = {name: model.data(model.index(r, 7)) for name, r in rows.items()}
        self.assertEqual(rom, {"a": "Yes", "b": "Yes", "c": "Yes", "d": "Yes", "e": "No"})
        self.assertEqual(verified, {"a": "", "b": "Good", "c": "Best available", "d": "Bad", "e": "Good"})
        self.assertEqual(model.COLUMNS[6:8], ["ROM", "Verified"])
        model.sort(7, Qt.SortOrder.DescendingOrder)
        self.assertEqual([model.data(model.index(r, 7)) for r in range(5)],
                         ["Good", "Good", "Best available", "Bad", ""])

    def test_stats_columns_and_sorting(self):
        model = GameTableModel([
            {"rom_name": "a", "title": "A", "play_count": 1, "play_time_seconds": 30, "last_played": "2026-01-02 10:00:00"},
            {"rom_name": "b", "title": "B", "play_count": 7, "play_time_seconds": 4000, "last_played": "2026-03-01 08:30:00"},
            {"rom_name": "c", "title": "C"},
        ])
        self.assertEqual(model.COLUMNS[9:], ["Plays", "Last Played", "Play Time"])
        model.sort(9, Qt.SortOrder.DescendingOrder)
        self.assertEqual([model.data(model.index(r, 1)) for r in range(3)], ["b", "a", "c"])
        model.sort(10, Qt.SortOrder.DescendingOrder)
        self.assertEqual([model.data(model.index(r, 1)) for r in range(3)], ["b", "a", "c"])
        model.sort(11, Qt.SortOrder.AscendingOrder)
        self.assertEqual(model.data(model.index(0, 1)), "c")
        row_b = [r for r in range(3) if model.data(model.index(r, 1)) == "b"][0]
        self.assertEqual(model.data(model.index(row_b, 9)), "7")
        self.assertEqual(model.data(model.index(row_b, 11)), "1h 06m")
        self.assertRegex(model.data(model.index(row_b, 10)), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")

    def test_hide_clones_keeps_orphans(self):
        games = [
            {"rom_name": "p", "title": "P", "is_clone": 0},
            {"rom_name": "c1", "title": "C1", "is_clone": 1, "parent_rom": "p"},
            {"rom_name": "c2", "title": "C2", "is_clone": 1, "parent_rom": "p"},
            {"rom_name": "orphan", "title": "Orphan", "is_clone": 1, "parent_rom": "not_in_list"},
        ]
        model = GameTableModel(games)
        self.assertEqual(model.game_count(), 4)
        self.assertEqual(model.rowCount(model.index(0, 0)) + model.rowCount(model.index(1, 0)), 2)
        model.set_hide_clones(True)
        self.assertEqual(model.game_count(), 2)
        titles = sorted(model.data(model.index(r, 0)) for r in range(model.rowCount()))
        self.assertEqual(titles, ["Orphan", "P"])
        self.assertEqual(model.rowCount(model.index(titles.index("P"), 0)), 0)
        model.set_hide_clones(False)
        self.assertEqual(model.game_count(), 4)


class WindowFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app, DEFAULT_THEME_ID)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        insert(self.db, "alpha", "Alpha", play_count=3, last_played="2026-05-01 10:00:00", play_time_seconds=120)
        insert(self.db, "beta", "Beta", play_count=9, last_played="2026-04-01 10:00:00", play_time_seconds=9000)
        insert(self.db, "gamma", "Gamma", play_count=0)
        insert(self.db, "gamma2", "Gamma Clone", parent="gamma")
        insert(self.db, "delta", "Delta", has_rom=0, verify_status="bad")
        for patcher in (
            patch.object(PathHelper, "get_base_dir", return_value=self.root),
            patch.object(PathHelper, "get_dir", side_effect=lambda n: self.root / n),
            patch("ui.main_window.DatabaseManager", return_value=self.db),
            patch.object(MainWindow, "_check_first_boot", lambda self: None),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        # Los hilos de fondo (miniaturas, índice de .dat) pueden seguir usando la base de datos.
        QThreadPool.globalInstance().waitForDone(5000)
        QTest.qWait(50)
        QThreadPool.globalInstance().waitForDone(5000)
        gc.collect()  # ventanas en ciclos: que se destruyan aquí y no en mitad de otro test
        self.temp.cleanup()

    def _titles(self, window):
        return [window.table_model.data(window.table_model.index(r, 0)) for r in range(window.table_model.rowCount())]

    def test_usage_categories(self):
        window = self._window()
        window._on_category_filtered("usage", "recent")
        self.assertEqual(self._titles(window), ["Alpha", "Beta"])  # más reciente primero
        self.assertFalse(window.table_view.isColumnHidden(10))
        window._on_category_filtered("usage", "most_played")
        self.assertEqual(self._titles(window), ["Beta", "Alpha"])
        window._on_category_filtered("usage", "never_played")
        self.assertEqual(sorted(self._titles(window)), ["Gamma"])  # el clon sin padre visible se anida
        window._on_category_filtered("all", "")
        self.assertEqual(self._titles(window), sorted(self._titles(window)))  # orden previo restaurado
        window.close()

    def test_recently_played_is_limited_to_20(self):
        for i in range(30):
            insert(self.db, f"r{i:02d}", f"Recent {i:02d}", play_count=1,
                   last_played=f"2026-06-{(i % 28) + 1:02d} 10:00:00")
        window = self._window()
        window._on_category_filtered("usage", "recent")
        self.assertEqual(window.table_model.game_count(), 20)
        window.close()

    def test_plays_column_and_most_played_folder_are_disabled(self):
        window = self._window()
        self.assertEqual(window.table_model.COLUMNS[9], "Plays")  # el código sigue ahí
        self.assertTrue(window.table_view.isColumnHidden(9))
        window.table_view.set_column_hidden(9, False)
        self.assertTrue(window.table_view.isColumnHidden(9))
        window._on_category_filtered("usage", "most_played")  # la lógica se conserva
        self.assertEqual(self._titles(window), ["Beta", "Alpha"])
        self.assertTrue(window.table_view.isColumnHidden(9))
        categories = []
        tree = window.folder_dock.tree
        for i in range(tree.topLevelItemCount()):
            categories.append(tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole))
        self.assertNotIn(("usage", "most_played"), categories)
        self.assertIn(("usage", "recent"), categories)
        window.close()

    def test_changing_category_keeps_the_search_applied(self):
        window = self._window()
        window.search_bar.setText("played:yes")
        window._flush_search()
        window._on_category_filtered("available", "1")
        self.assertEqual(sorted(self._titles(window)), ["Alpha", "Beta"])
        self.assertIn("games found", window.status_count_lbl.text())
        window.close()

    def test_verify_category_and_search(self):
        window = self._window()
        window._on_category_filtered("verify", "bad")
        self.assertEqual(self._titles(window), ["Delta"])
        window._on_category_filtered("all", "")
        window.search_bar.setText("verified:bad")
        window._flush_search()
        self.assertEqual(self._titles(window), ["Delta"])
        window.close()

    def test_field_search_in_window(self):
        window = self._window()
        window.search_bar.setText("played:yes -alpha")
        window._flush_search()
        self.assertEqual(self._titles(window), ["Beta"])
        self.assertIn("1 games found", window.status_count_lbl.text())
        window.close()

    def test_play_session_is_recorded(self):
        window = self._window()
        window.mame_runner.last_rom = "gamma"
        window._on_mame_started()
        QTest.qWait(1100)
        with patch.object(window, "showNormal"), patch.object(window, "showMaximized"):
            window._on_mame_finished(0)
        game = self.db.get_game("gamma")
        self.assertGreaterEqual(game["play_time_seconds"], 1)
        in_memory = next(g for g in window.all_games if g["rom_name"] == "gamma")
        self.assertEqual(in_memory["play_time_seconds"], game["play_time_seconds"])
        window.close()

    def test_hide_clones_action_persists_and_updates_count(self):
        window = self._window()
        self.assertIn("5 games in", window.status_count_lbl.text())
        window.hide_clones_act.setChecked(True)
        self.assertIn("4 games in", window.status_count_lbl.text())
        window.close()
        with patch.object(PathHelper, "get_base_dir", return_value=self.root):
            self.assertTrue(ConfigManager().get_hide_clones())
        restored = self._window()
        self.assertTrue(restored.hide_clones_act.isChecked())
        self.assertTrue(restored.table_model.hide_clones)
        restored.close()

    def test_grid_view_toggle_selection_and_persistence(self):
        window = self._window()
        window.show()
        self.assertIs(window.central_stack.currentWidget(), window.table_view)
        window.grid_view_act.setChecked(True)
        self.assertIs(window.central_stack.currentWidget(), window.grid_view)
        QTest.qWait(50)
        self.assertEqual(window.grid_model.rowCount(), 5)  # incluye el clon anidado

        window.grid_view.select_rom("beta")
        self.assertEqual(window.selected_rom, "beta")

        launched = []
        window.grid_view.play_requested.connect(launched.append)
        with patch.object(window.mame_runner, "launch_game") as launch:
            window.grid_view.play_requested.emit("alpha")
        self.assertEqual(launched, ["alpha"])
        launch.assert_called_once_with("alpha")

        window.search_bar.setText("alp")
        window._flush_search()
        QTest.qWait(50)
        self.assertEqual(window.grid_model.rowCount(), 1)
        window.close()

        restored = self._window()
        self.assertIs(restored.central_stack.currentWidget(), restored.grid_view)
        restored.close()

    def test_double_click_on_search_bar_opens_filter_menu(self):
        window = self._window()
        window.show()
        shown = []
        with patch.object(SearchLineEdit, "show_filter_menu", lambda self: shown.append(True)):
            QTest.mouseDClick(window.search_bar, Qt.MouseButton.LeftButton)
        self.assertEqual(shown, [True])
        window.close()

    def test_filter_menu_inserts_terms(self):
        window = self._window()
        bar = window.search_bar
        menu = bar.build_filter_menu()
        titles = [a.text() for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(len(titles), 1 + len(FILTER_SUGGESTIONS))
        simple = next(a for a in menu.actions() if a.text().startswith("mfr:"))
        bar.setText("metal")
        simple.trigger()
        self.assertEqual(bar.text(), "metal mfr:")
        self.assertEqual(bar.cursorPosition(), len(bar.text()))
        clone_menu = next(a for a in menu.actions() if a.text().startswith("clone:")).menu()
        next(a for a in clone_menu.actions() if a.text() == "clone:no").trigger()
        self.assertEqual(bar.text(), "metal mfr: clone:no ")
        window.close()

    def test_every_suggested_filter_is_a_valid_search_field(self):
        for field_name, _description, values in FILTER_SUGGESTIONS:
            self.assertIn(field_name, FIELD_ALIASES)
            for value in values:
                self.assertFalse(parse_query(f"{field_name}:{value}").is_empty, f"{field_name}:{value}")

    def test_every_documented_shortcut_exists(self):
        window = self._window()
        actions = {a.shortcut().toString() for a in window.findChildren(type(window.hide_clones_act))}
        for keys, _description in SHORTCUTS:
            if keys in ("Enter", "Double-click") or keys.startswith("Double-click"):
                continue  # los gestiona la tabla, no una QAction
            self.assertIn(keys, actions, f"{keys} está documentado pero no existe")
        window.close()

    def _window(self):
        return _loaded(MainWindow())


if __name__ == "__main__":
    unittest.main(verbosity=2)
