import codecs
import sqlite3
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import BinaryIO, Optional

from PyQt6.QtCore import QThread, pyqtSignal

from database.db_manager import DatabaseManager
from utils.path_helper import PathHelper
from utils.logger import get_logger

log = get_logger(__name__)

CATALOG_FINGERPRINT_KEY = "mame_catalog_fingerprint"


def get_mame_fingerprint(mame_exe: Path) -> str:
    """Huella barata para invalidar el catálogo al cambiar el core."""
    resolved = mame_exe.resolve()
    stat = resolved.stat()
    return f"{resolved}|{stat.st_size}|{stat.st_mtime_ns}"


class IncrementalXMLDecoder:
    """Decodificador incremental compatible con UTF-8/UTF-16 y bytes nulos."""

    def __init__(self):
        self._decoder = None
        self._pending = b""

    def feed(self, data: bytes = b"", final: bool = False) -> str:
        if self._decoder is None:
            self._pending += data
            if not final and len(self._pending) < 3:
                return ""

            raw = self._pending
            self._pending = b""
            if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                encoding = "utf-16"
            elif raw.startswith(b"\xef\xbb\xbf"):
                encoding = "utf-8-sig"
            else:
                encoding = "utf-8"

            self._decoder = codecs.getincrementaldecoder(encoding)(errors="ignore")
            decoded = self._decoder.decode(raw, final)
        else:
            decoded = self._decoder.decode(data, final)
        return decoded.replace("\x00", "")


class RomsetImportThread(QThread):
    """Importa -listxml progresivamente sin construir el XML completo en memoria."""

    BATCH_SIZE = 1000
    READ_SIZE = 256 * 1024

    progress = pyqtSignal(str)
    import_finished = pyqtSignal(int)
    import_error = pyqtSignal(str)

    UPSERT_SQL = """
        INSERT INTO games
            (rom_name, title, year, manufacturer, driver, driver_status,
             is_clone, parent_rom, has_rom)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
        ON CONFLICT(rom_name) DO UPDATE SET
            title = excluded.title,
            year = excluded.year,
            manufacturer = excluded.manufacturer,
            driver = excluded.driver,
            driver_status = excluded.driver_status,
            is_clone = excluded.is_clone,
            parent_rom = excluded.parent_rom
    """

    def __init__(self, db_manager: DatabaseManager):
        super().__init__()
        self.db_manager = db_manager

    def run(self):
        mame_exe = PathHelper.get_mame_executable()
        if not mame_exe or not mame_exe.exists():
            self.import_error.emit("mame.exe was not found. Configure its path before importing the romset.")
            return

        try:
            fingerprint = get_mame_fingerprint(mame_exe)
        except OSError as exc:
            self.import_error.emit(f"Could not identify mame.exe: {exc}")
            return

        self.progress.emit("Running mame.exe -listxml (streaming)...")
        process: Optional[subprocess.Popen] = None
        try:
            # stderr va a un archivo temporal para no bloquear el pipe ni acumular RAM.
            with tempfile.TemporaryFile() as stderr_file:
                process = subprocess.Popen(
                    [str(mame_exe), "-listxml"],
                    stdout=subprocess.PIPE,
                    stderr=stderr_file,
                    cwd=str(mame_exe.parent),
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if process.stdout is None:
                    raise RuntimeError("Could not open the XML output of mame.exe.")

                try:
                    with self.db_manager.connection() as conn:
                        conn.execute("CREATE TEMP TABLE _current_machines (rom_name TEXT PRIMARY KEY)")
                        self.progress.emit("Parsing and importing the XML catalog in batches...")
                        try:
                            count = self._parse_stream(process.stdout, conn)
                        finally:
                            process.stdout.close()
                        return_code = process.wait()

                        if return_code != 0:
                            stderr_file.seek(0)
                            detail = stderr_file.read(8192).decode("utf-8", errors="ignore").strip()
                            message = f"mame.exe -listxml exited with code {return_code}."
                            if detail:
                                message += f"\n{detail}"
                            raise RuntimeError(message)
                        if count == 0:
                            raise RuntimeError("mame.exe -listxml returned no machines.")
                        if get_mame_fingerprint(mame_exe) != fingerprint:
                            raise RuntimeError("mame.exe changed during the import; please try again.")

                        # Solo se purga después de importar y validar el catálogo completo.
                        conn.execute(
                            "DELETE FROM custom_folders WHERE folder_name != 'Favorites' "
                            "AND rom_name NOT IN (SELECT rom_name FROM _current_machines)"
                        )
                        conn.execute(
                            "DELETE FROM games WHERE rom_name NOT IN "
                            "(SELECT rom_name FROM _current_machines)"
                        )
                        # Favorites.ini puede contener ROMs de otra versión; se
                        # conservan en el archivo y se marcan si vuelven al core.
                        conn.execute("""
                            UPDATE games SET is_favorite = CASE
                                WHEN is_favorite = 1 OR rom_name IN (
                                    SELECT rom_name FROM custom_folders
                                    WHERE folder_name = 'Favorites'
                                ) THEN 1 ELSE 0
                            END
                        """)
                        conn.execute("""
                            INSERT INTO app_metadata (key, value) VALUES (?, ?)
                            ON CONFLICT(key) DO UPDATE SET value = excluded.value
                        """, (CATALOG_FINGERPRINT_KEY, fingerprint))
                        conn.execute("DROP TABLE _current_machines")
                except Exception:
                    self._stop_process(process)
                    raise
        except Exception as exc:
            log.exception("Catalog import failed")
            self.import_error.emit(f"Error importing the catalog: {exc}")
            return

        log.info("Catalog import finished: %d games", count)
        self.import_finished.emit(count)

    @staticmethod
    def _stop_process(process: subprocess.Popen):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def _parse_stream(self, stdout: BinaryIO, conn: sqlite3.Connection) -> int:
        parser = ET.XMLPullParser(events=("start", "end"))
        decoder = IncrementalXMLDecoder()
        stack = []
        rows = []
        imported = 0

        def flush_batch():
            nonlocal imported
            if not rows:
                return
            conn.executemany(self.UPSERT_SQL, rows)
            conn.executemany(
                "INSERT INTO _current_machines (rom_name) VALUES (?)",
                ((row[0],) for row in rows),
            )
            imported += len(rows)
            rows.clear()
            if imported % 5000 == 0:
                self.progress.emit(f"Imported {imported} games...")

        def consume_events():
            for event, element in parser.read_events():
                if event == "start":
                    stack.append(element)
                    continue

                if element.tag == "machine":
                    row = self._machine_row(element)
                    if row:
                        rows.append(row)
                        if len(rows) >= self.BATCH_SIZE:
                            flush_batch()

                    # Eliminar la máquina del padre evita que el root retenga
                    # decenas de miles de elementos vacíos hasta terminar.
                    if len(stack) >= 2:
                        stack[-2].remove(element)
                    element.clear()
                if stack:
                    stack.pop()

        while True:
            chunk = stdout.read(self.READ_SIZE)
            if not chunk:
                break
            text = decoder.feed(chunk)
            if text:
                parser.feed(text)
            consume_events()

        final_text = decoder.feed(b"", final=True)
        if final_text:
            parser.feed(final_text)
        consume_events()
        parser.close()
        consume_events()
        flush_batch()
        return imported

    @staticmethod
    def _machine_row(machine: ET.Element) -> Optional[tuple]:
        if machine.get("isdevice") == "yes":
            return None

        rom_name = machine.get("name", "").lower()
        if not rom_name:
            return None

        is_clone = 1 if "cloneof" in machine.attrib else 0
        parent_rom = machine.get("cloneof", "")
        description = machine.find("description")
        title = description.text if description is not None and description.text else rom_name
        year_element = machine.find("year")
        year = year_element.text if year_element is not None and year_element.text else "Unknown"
        manufacturer_element = machine.find("manufacturer")
        manufacturer = (
            manufacturer_element.text
            if manufacturer_element is not None and manufacturer_element.text
            else "Unknown"
        )
        driver_element = machine.find("driver")
        driver_status = driver_element.get("status", "good") if driver_element is not None else "good"
        source_file = machine.get("sourcefile", "")
        return (
            rom_name,
            title,
            year,
            manufacturer,
            source_file,
            driver_status,
            is_clone,
            parent_rom,
        )
