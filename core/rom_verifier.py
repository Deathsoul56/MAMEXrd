import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QThread, pyqtSignal

from database.db_manager import DatabaseManager
from utils.logger import get_logger
from utils.path_helper import PathHelper

log = get_logger(__name__)

_LINE_RE = re.compile(
    r"^romset\s+(\S+)(?:\s+\[[^\]]*\])?\s+is\s+(good|bad|best available)\b", re.IGNORECASE
)
BATCH_SIZE = 200


def parse_verify_line(line: str) -> Optional[Tuple[str, str]]:
    """Interpreta una línea de `mame -verifyroms`: devuelve (rom, estado) o None.

    Estados: good, bestavailable, bad.
    """
    match = _LINE_RE.match(line.strip())
    if not match:
        return None
    status = match.group(2).lower().replace(" ", "")
    return match.group(1).lower(), status


class RomVerifyThread(QThread):
    """Ejecuta `mame -verifyroms` en segundo plano y guarda el estado de cada set.

    Siempre termina con `verify_finished` (resumen) o `verify_error` (mensaje).
    """
    progress = pyqtSignal(int)          # sets verificados hasta ahora
    verify_finished = pyqtSignal(dict)  # {"good": n, "bestavailable": n, "bad": n}
    verify_error = pyqtSignal(str)

    def __init__(self, db_manager: DatabaseManager, command: Optional[List[str]] = None,
                 working_dir: Optional[Path] = None):
        super().__init__()
        self.db_manager = db_manager
        self._command = command
        self._working_dir = working_dir
        self._cancelled = False
        self._process: Optional[subprocess.Popen] = None

    def cancel(self) -> None:
        self._cancelled = True
        process = self._process
        if process and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass

    def run(self) -> None:
        command, cwd = self._command, self._working_dir
        if command is None:
            mame_exe = PathHelper.get_mame_executable()
            if not mame_exe or not mame_exe.exists():
                self.verify_error.emit("mame.exe was not found. Configure its path first.")
                return
            command, cwd = [str(mame_exe), "-verifyroms"], mame_exe.parent

        counts: Dict[str, int] = {"good": 0, "bestavailable": 0, "bad": 0}
        batch: Dict[str, str] = {}
        last_line = ""
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._process = subprocess.Popen(
                command, cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, creationflags=flags,
            )
            assert self._process.stdout is not None
            for raw in self._process.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip()
                if line.strip():
                    last_line = line.strip()
                parsed = parse_verify_line(line)
                if not parsed:
                    continue
                rom, status = parsed
                batch[rom] = status
                counts[status] += 1
                if len(batch) >= BATCH_SIZE:
                    self.db_manager.set_verify_results(batch)
                    batch = {}
                    self.progress.emit(sum(counts.values()))
            self._process.wait()
            self.db_manager.set_verify_results(batch)
        except OSError as exc:
            log.exception("ROM verification failed to run")
            self.verify_error.emit(f"Could not run mame.exe -verifyroms:\n{exc}")
            return
        except Exception as exc:
            log.exception("ROM verification failed")
            self.verify_error.emit(f"ROM verification failed:\n{exc}")
            return
        finally:
            self._process = None

        if self._cancelled:
            self.verify_error.emit("Verification was cancelled. Partial results were kept.")
            return
        if not sum(counts.values()):
            detail = f"\n\n{last_line}" if last_line else ""
            log.warning("mame -verifyroms returned no sets.%s", detail.replace("\n", " "))
            self.verify_error.emit(f"MAME did not report any ROM sets to verify.{detail}")
            return

        log.info("ROM verification finished: %s", counts)
        self.verify_finished.emit(counts)
