from pathlib import Path
from typing import Dict, Optional

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal, pyqtSlot

from database.db_manager import DatabaseManager
from utils.path_helper import PathHelper
from utils.logger import get_logger
log = get_logger(__name__)


class DATParser:
    """Parser puro para archivos history.dat y mameinfo.dat."""

    def __init__(self, dat_filename: str = "history.dat"):
        self.dat_path = PathHelper.get_base_dir() / dat_filename
        self.entries: Dict[str, str] = {}

    @staticmethod
    def parse_file(dat_path: Path) -> Dict[str, str]:
        """Parsea un DAT y devuelve sus entradas indexadas por nombre de ROM."""
        entries: Dict[str, str] = {}
        current_roms = []
        current_text = []
        in_entry = False

        with dat_path.open("r", encoding="utf-8", errors="ignore") as file:
            for line in file:
                line_str = line.strip()
                if line_str.startswith("$info="):
                    raw_roms = line_str.split("=", 1)[1]
                    current_roms = [
                        rom.strip().lower()
                        for rom in raw_roms.split(",")
                        if rom.strip()
                    ]
                    current_text = []
                    in_entry = True
                elif line_str.startswith("$bio"):
                    continue
                elif line_str.startswith("$end"):
                    if in_entry:
                        text_block = "\n".join(current_text)
                        for rom in current_roms:
                            entries[rom] = text_block
                        in_entry = False
                        current_roms = []
                        current_text = []
                elif in_entry:
                    current_text.append(line)

        return entries

    def parse(self):
        """API de compatibilidad; la ventana principal usa DATIndexTask."""
        if not self.dat_path.exists():
            return
        try:
            self.entries = self.parse_file(self.dat_path)
        except Exception as exc:
            log.error(f"Error parsing {self.dat_path.name}: {exc}")

    def get_info(self, rom_name: str) -> Optional[str]:
        """Obtiene la información asociada a una ROM."""
        return self.entries.get(rom_name.lower())


class DATIndexSignals(QObject):
    finished = pyqtSignal(object)
    failed = pyqtSignal(object)


class DATIndexTask(QRunnable):
    """Indexa un DAT solo cuando su ruta, tamaño o fecha han cambiado."""

    def __init__(self, db_manager: DatabaseManager, filename: str, dat_path: Path):
        super().__init__()
        self.db_manager = db_manager
        self.filename = filename
        self.dat_path = dat_path
        self.signals = DATIndexSignals()

    @pyqtSlot()
    def run(self):
        try:
            if not self.dat_path.exists():
                self.db_manager.clear_dat_entries(self.filename)
                self.signals.finished.emit({"task": self, "filename": self.filename, "count": 0})
                return

            resolved_path = self.dat_path.resolve()
            stat = self.dat_path.stat()
            signature = (str(resolved_path), stat.st_size, stat.st_mtime_ns)
            if self.db_manager.get_dat_signature(self.filename) == signature:
                self.signals.finished.emit({"task": self, "filename": self.filename, "count": -1})
                return

            entries = DATParser.parse_file(self.dat_path)
            final_stat = self.dat_path.stat()
            if (final_stat.st_size, final_stat.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
                raise RuntimeError("The file changed while it was being indexed; please try again.")

            self.db_manager.replace_dat_entries(
                self.filename,
                resolved_path,
                stat.st_size,
                stat.st_mtime_ns,
                entries,
            )
            self.signals.finished.emit({
                "task": self,
                "filename": self.filename,
                "count": len(entries),
            })
        except Exception as exc:
            self.signals.failed.emit({
                "task": self,
                "filename": self.filename,
                "error": str(exc),
            })
