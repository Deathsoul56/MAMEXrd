import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtWidgets import QApplication

from core import rom_verifier
from core.rom_verifier import RomVerifyThread, parse_verify_line
from database.db_manager import DatabaseManager


class ParseTests(unittest.TestCase):
    def test_parse_lines(self):
        self.assertEqual(parse_verify_line("romset pacman is good"), ("pacman", "good"))
        self.assertEqual(parse_verify_line("romset puckman [pacman] is best available"),
                         ("puckman", "bestavailable"))
        self.assertEqual(parse_verify_line("romset foo is bad"), ("foo", "bad"))
        self.assertEqual(parse_verify_line("  ROMSET Foo2 IS GOOD  "), ("foo2", "good"))
        self.assertIsNone(parse_verify_line("romset foo not found"))
        self.assertIsNone(parse_verify_line("  pacman.6e  NOT FOUND"))
        self.assertIsNone(parse_verify_line(""))


class VerifyThreadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        with self.db.connection() as conn:
            for rom in ("pacman", "puckman", "foo", "missing"):
                conn.execute(
                    "INSERT INTO games (rom_name, title, year, manufacturer, driver, has_rom) "
                    "VALUES (?, ?, '1980', 'X', 'd', ?)", (rom, rom, 0 if rom == "missing" else 1))

    def tearDown(self):
        self.temp.cleanup()

    def _run(self, script, names=None):
        finished, errors = [], []
        thread = RomVerifyThread(self.db, names=names, command=[sys.executable, "-c", script],
                                 working_dir=self.root)
        thread.verify_finished.connect(finished.append)
        thread.verify_error.connect(errors.append)
        thread.run()
        return finished, errors

    def _status(self):
        with self.db.connection() as conn:
            return {r["rom_name"]: r["verify_status"] for r in conn.execute("SELECT rom_name, verify_status FROM games")}

    def test_results_are_stored_and_summarized(self):
        script = (
            "print('romset pacman is good')\n"
            "print('pacman.6e: checking')\n"
            "print('romset puckman [pacman] is best available')\n"
            "print('romset foo is bad')\n"
        )
        finished, errors = self._run(script)
        self.assertEqual(errors, [])
        self.assertEqual(finished, [{"good": 1, "bestavailable": 1, "bad": 1}])
        status = self._status()
        self.assertEqual(status["pacman"], "good")
        self.assertEqual(status["puckman"], "bestavailable")
        self.assertEqual(status["foo"], "bad")
        self.assertIsNone(status["missing"])

    def test_default_candidates_are_the_games_that_can_exist(self):
        with self.db.connection() as conn:
            conn.execute("INSERT INTO games (rom_name, title, is_clone, parent_rom, has_rom) VALUES ('kid', 'Kid', 1, 'pacman', 0)")
            conn.execute("INSERT INTO games (rom_name, title, is_clone, parent_rom, has_rom) VALUES ('stray', 'Stray', 1, 'missing', 0)")
        self.assertEqual(self.db.get_verify_candidates(), ["foo", "kid", "pacman", "puckman"])

    def test_names_are_passed_to_mame_in_batches(self):
        script = (
            "import sys\n"
            "for name in sys.argv[1:]:\n"
            "    print(f'romset {name} is good')\n"
        )
        names = [f"g{i}" for i in range(rom_verifier.NAMES_PER_CALL + 5)]
        with self.db.connection() as conn:
            conn.executemany("INSERT INTO games (rom_name, title, has_rom) VALUES (?, ?, 1)", [(n, n) for n in names])
        progress = []
        thread = RomVerifyThread(self.db, names=names, command=[sys.executable, "-c", script], working_dir=self.root)
        thread.progress.connect(lambda done, total: progress.append((done, total)))
        finished = []
        thread.verify_finished.connect(finished.append)
        thread.run()
        self.assertEqual(finished, [{"good": len(names), "bestavailable": 0, "bad": 0}])
        self.assertEqual(progress[-1], (len(names), len(names)))
        self.assertEqual(self._status()["g404"], "good")

    def test_games_mame_no_longer_lists_lose_their_stale_verdict(self):
        with self.db.connection() as conn:
            conn.execute("UPDATE games SET verify_status = 'good' WHERE rom_name = 'foo'")
            conn.execute("UPDATE games SET rom_via_parent = 1 WHERE rom_name = 'foo'")
        finished, errors = self._run("print('romset pacman is good')")
        self.assertEqual(errors, [])
        row = self.db.get_game("foo")
        self.assertIsNone(row["verify_status"])
        self.assertEqual(row["rom_via_parent"], 0)

    def test_cancelled_run_keeps_previous_results(self):
        with self.db.connection() as conn:
            conn.execute("UPDATE games SET verify_status = 'good' WHERE rom_name = 'foo'")
        thread = RomVerifyThread(self.db, command=[sys.executable, "-c", "print('romset pacman is good')"],
                                 working_dir=self.root)
        errors = []
        thread.verify_error.connect(errors.append)
        thread.cancel()
        thread.run()
        self.assertIn("cancelled", errors[0])
        self.assertEqual(self._status()["foo"], "good")

    def test_nothing_to_verify_finishes_without_running_mame(self):
        with self.db.connection() as conn:
            conn.execute("UPDATE games SET has_rom = 0")
        finished, errors = self._run("raise SystemExit('mame must not run')")
        self.assertEqual(errors, [])
        self.assertEqual(finished, [{"good": 0, "bestavailable": 0, "bad": 0}])

    def test_no_sets_reported_is_an_error(self):
        finished, errors = self._run("print('nothing to verify here')")
        self.assertEqual(finished, [])
        self.assertIn("did not report", errors[0])
        self.assertIn("nothing to verify here", errors[0])

    def test_missing_executable_is_an_error(self):
        finished, errors = [], []
        thread = RomVerifyThread(self.db, command=[str(self.root / "no_such_mame.exe")])
        thread.verify_finished.connect(finished.append)
        thread.verify_error.connect(errors.append)
        thread.run()
        self.assertEqual(finished, [])
        self.assertIn("Could not run", errors[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
