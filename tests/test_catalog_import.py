import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
TEMP_ROOT = None  # carpeta temporal del sistema

from PyQt6.QtWidgets import QApplication

from core.romset_importer import (
    CATALOG_FINGERPRINT_KEY,
    RomsetImportThread,
    get_mame_fingerprint,
)
from database.db_manager import DatabaseManager
from scripts.package_release import BUILD_CMD, find_exe
from ui.main_window import MainWindow
from utils.path_helper import PathHelper


XML_TEXT = """<?xml version="1.0" encoding="{encoding}"?>
<mame>
  <machine name="pacman" sourcefile="pacman.cpp">
    <description>Pac-Man &amp; Friends</description>
    <year>1980</year>
    <manufacturer>Namco</manufacturer>
    <driver status="good"/>
  </machine>
  <machine name="pacmana" sourcefile="pacman.cpp" cloneof="pacman">
    <description>Pac-Man Clone</description>
    <year>1980</year>
    <manufacturer>Namco</manufacturer>
    <driver status="imperfect"/>
  </machine>
  <machine name="internal" isdevice="yes">
    <description>Internal</description>
  </machine>
</mame>
"""


class ChunkStream(io.BytesIO):
    def __init__(self, data, chunk_size):
        super().__init__(data)
        self.chunk_size = chunk_size

    def read(self, size=-1):
        if size is None or size < 0:
            size = self.chunk_size
        return super().read(min(size, self.chunk_size))


class FakeProcess:
    def __init__(self, xml_bytes, return_code=0, chunk_size=7):
        self.stdout = ChunkStream(xml_bytes, chunk_size)
        self.return_code = return_code
        self.terminated = False

    def wait(self, timeout=None):
        return self.return_code

    def poll(self):
        return self.return_code

    def terminate(self):
        self.terminated = True
        self.return_code = -1

    def kill(self):
        self.return_code = -1


class ConnectionProxy:
    def __init__(self, connection, upsert_sql):
        self.connection = connection
        self.upsert_sql = upsert_sql
        self.batch_sizes = []

    def executemany(self, sql, parameters):
        if sql == self.upsert_sql:
            self.batch_sizes.append(len(parameters))
        return self.connection.executemany(sql, parameters)

    def __getattr__(self, name):
        return getattr(self.connection, name)


class Phase3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True, dir=TEMP_ROOT)
        self.root = Path(self.temp.name)
        self.db = DatabaseManager(self.root / "cache.db")
        self.importer = RomsetImportThread(self.db)

    def tearDown(self):
        self.temp.cleanup()

    def seed_ghost_and_existing(self):
        with self.db.connection() as conn:
            conn.execute("""
                INSERT INTO games (rom_name, title, play_count)
                VALUES ('ghost', 'Ghost', 0), ('pacman', 'Old Pac-Man', 7)
            """)
            conn.executemany(
                "INSERT INTO custom_folders (folder_name, rom_name) VALUES ('Favorites', ?)",
                [("ghost",), ("pacman",)],
            )

    def test_fragmented_stream_parses_utf8_and_utf16(self):
        cases = (
            ("utf-8", 1),
            ("utf-8-sig", 3),
            ("utf-16", 5),
        )
        for encoding, chunk_size in cases:
            with self.subTest(encoding=encoding):
                declaration_encoding = "UTF-16" if encoding == "utf-16" else "UTF-8"
                xml_bytes = XML_TEXT.format(encoding=declaration_encoding).encode(encoding)
                stream = ChunkStream(xml_bytes, chunk_size)
                with self.db.connection() as conn:
                    conn.execute("DROP TABLE IF EXISTS temp._current_machines")
                    conn.execute("CREATE TEMP TABLE _current_machines (rom_name TEXT PRIMARY KEY)")
                    count = self.importer._parse_stream(stream, conn)

                self.assertEqual(count, 2)
                games = {game["rom_name"]: game for game in self.db.get_all_games()}
                self.assertEqual(set(games), {"pacman", "pacmana"})
                self.assertEqual(games["pacman"]["title"], "Pac-Man & Friends")
                self.assertEqual(games["pacmana"]["parent_rom"], "pacman")
                self.assertEqual(games["pacmana"]["driver_status"], "imperfect")

    def test_rows_are_written_in_bounded_batches(self):
        machines = "".join(
            f'<machine name="game{index}"><description>Game {index}</description></machine>'
            for index in range(12)
        )
        xml = f'<?xml version="1.0"?><mame>{machines}</mame>'.encode()
        self.importer.BATCH_SIZE = 5
        with self.db.connection() as conn:
            conn.execute("CREATE TEMP TABLE _current_machines (rom_name TEXT PRIMARY KEY)")
            proxy = ConnectionProxy(conn, self.importer.UPSERT_SQL)
            count = self.importer._parse_stream(ChunkStream(xml, 11), proxy)
        self.assertEqual(count, 12)
        self.assertEqual(proxy.batch_sizes, [5, 5, 2])

    def test_full_import_streams_purges_and_stores_fingerprint(self):
        self.seed_ghost_and_existing()
        mame = self.root / "mame.exe"
        mame.write_bytes(b"fake mame")
        fingerprint = get_mame_fingerprint(mame)
        process = FakeProcess(XML_TEXT.format(encoding="UTF-8").encode())
        finished = []
        errors = []

        with patch.object(PathHelper, "get_mame_executable", return_value=mame), \
             patch("core.romset_importer.subprocess.Popen", return_value=process) as popen_mock:
            self.importer.import_finished.connect(finished.append)
            self.importer.import_error.connect(errors.append)
            self.importer.run()

        self.assertEqual(errors, [])
        self.assertEqual(finished, [2])
        self.assertEqual(popen_mock.call_args.kwargs["stdout"], subprocess.PIPE)
        self.assertNotIn("capture_output", popen_mock.call_args.kwargs)
        self.assertEqual(self.db.get_metadata(CATALOG_FINGERPRINT_KEY), fingerprint)

        games = {game["rom_name"]: game for game in self.db.get_all_games()}
        self.assertEqual(set(games), {"pacman", "pacmana"})
        self.assertEqual(games["pacman"]["play_count"], 7)
        self.assertEqual(set(self.db.get_roms_in_folder("Favorites")), {"ghost", "pacman"})

    def test_failed_mame_process_rolls_back_everything(self):
        self.seed_ghost_and_existing()
        mame = self.root / "mame.exe"
        mame.write_bytes(b"fake mame")
        process = FakeProcess(XML_TEXT.format(encoding="UTF-8").encode(), return_code=2)
        finished = []
        errors = []

        with patch.object(PathHelper, "get_mame_executable", return_value=mame), \
             patch("core.romset_importer.subprocess.Popen", return_value=process):
            self.importer.import_finished.connect(finished.append)
            self.importer.import_error.connect(errors.append)
            self.importer.run()

        self.assertEqual(finished, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("code 2", errors[0])
        games = {game["rom_name"]: game for game in self.db.get_all_games()}
        self.assertEqual(set(games), {"ghost", "pacman"})
        self.assertEqual(games["pacman"]["title"], "Old Pac-Man")
        self.assertIsNone(self.db.get_metadata(CATALOG_FINGERPRINT_KEY))

    def test_catalog_invalidation_uses_mame_fingerprint(self):
        mame = self.root / "mame.exe"
        mame.write_bytes(b"version one")
        fingerprint = get_mame_fingerprint(mame)
        self.db.set_metadata(CATALOG_FINGERPRINT_KEY, fingerprint)
        self.assertFalse(self.db.has_games())
        self.seed_ghost_and_existing()
        self.assertTrue(self.db.has_games())
        window_state = SimpleNamespace(db_manager=self.db)

        with patch.object(PathHelper, "get_mame_executable", return_value=mame):
            self.assertFalse(MainWindow._catalog_needs_import(window_state))
            mame.write_bytes(b"version two is different")
            self.assertTrue(MainWindow._catalog_needs_import(window_state))

    def test_packager_uses_single_self_contained_executable(self):
        self.assertIn("--onefile", BUILD_CMD)
        build = self.root / "build"
        build.mkdir()
        exe = build / "MAMEXrd.exe"
        exe.touch()
        self.assertEqual(find_exe(build), exe)

        standalone = self.root / "standalone" / "main.dist"
        standalone.mkdir(parents=True)
        (standalone / "MAMEXrd.exe").touch()
        with self.assertRaises(SystemExit):
            find_exe(standalone.parent.parent)


if __name__ == "__main__":
    unittest.main(verbosity=2)
