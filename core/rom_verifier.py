import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QThread, pyqtSignal

from database.db_manager import DatabaseManager
from utils.logger import get_logger
from utils.path_helper import PathHelper

log = get_logger(__name__)

_LINE_RE = re.compile(
    r"^romset\s+(\S+)(?:\s+\[[^\]]*\])?\s+is\s+(good|bad|best available)\b", re.IGNORECASE
)
DB_BATCH_SIZE = 200
# Nombres por llamada a mame.exe: unos 8 caracteres por nombre, muy por debajo del límite
# de 32.000 caracteres de la línea de comandos de Windows.
NAMES_PER_CALL = 400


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
    """Verifica con `mame -verifyroms <nombres>` solo los juegos que pueden existir.

    Verificar el catálogo entero tarda minutos; los candidatos (juegos con archivo propio y
    clones cuyo padre existe) son una pequeña fracción. Siempre termina con `verify_finished`
    (resumen) o `verify_error` (mensaje).
    """
    progress = pyqtSignal(int, int)     # (veredictos hasta ahora, juegos a verificar)
    verify_finished = pyqtSignal(dict)  # {"good": n, "bestavailable": n, "bad": n}
    verify_error = pyqtSignal(str)

    def __init__(self, db_manager: DatabaseManager, names: Optional[Sequence[str]] = None,
                 command: Optional[List[str]] = None, working_dir: Optional[Path] = None):
        super().__init__()
        self.db_manager = db_manager
        self._names = list(names) if names is not None else None
        self._command = command
        self._working_dir = working_dir
        self._cancelled = False
        self._process: Optional[subprocess.Popen] = None

    @property
    def was_cancelled(self) -> bool:
        return self._cancelled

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

        try:
            names = self._names if self._names is not None else self.db_manager.get_verify_candidates()
            counts: Dict[str, int] = {"good": 0, "bestavailable": 0, "bad": 0}
            seen: set = set()
            last_line = ""
            for start in range(0, len(names), NAMES_PER_CALL):
                if self._cancelled:
                    break
                last_line = self._verify_batch(command, cwd, names[start:start + NAMES_PER_CALL],
                                               counts, seen, len(names)) or last_line
        except OSError as exc:
            log.exception("ROM verification failed to run")
            self.verify_error.emit(f"Could not run mame.exe -verifyroms:\n{exc}")
            return
        except Exception as exc:
            log.exception("ROM verification failed")
            self.verify_error.emit(f"ROM verification failed:\n{exc}")
            return

        if self._cancelled:
            self.verify_error.emit("Verification was cancelled. Partial results were kept.")
            return
        if names and not seen:
            detail = f"\n\n{last_line}" if last_line else ""
            log.warning("mame -verifyroms returned no sets.%s", detail.replace("\n", " "))
            self.verify_error.emit(f"MAME did not report any ROM sets to verify.{detail}")
            return

        # Lo que MAME no lista ya no es jugable: se borra el veredicto de una pasada anterior.
        try:
            self.db_manager.clear_verify_results(set(names) - seen)
        except Exception as exc:
            log.exception("Could not clear stale verification results")
            self.verify_error.emit(f"ROM verification failed:\n{exc}")
            return
        log.info("ROM verification finished: %s (%d checked)", counts, len(names))
        self.verify_finished.emit(counts)

    def _verify_batch(self, command: List[str], cwd: Optional[Path], names: Sequence[str],
                      counts: Dict[str, int], seen: set, total: int) -> str:
        """Ejecuta mame para un lote de nombres; devuelve la última línea que imprimió."""
        pending: Dict[str, str] = {}
        last_line = ""
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        process = self._process = subprocess.Popen(
            command + list(names), cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, creationflags=flags,
        )
        try:
            assert process.stdout is not None
            for raw in process.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip()
                if line.strip():
                    last_line = line.strip()
                parsed = parse_verify_line(line)
                if not parsed:
                    continue
                rom, status = parsed
                pending[rom] = status
                seen.add(rom)
                counts[status] += 1
                if len(pending) >= DB_BATCH_SIZE:
                    self.db_manager.set_verify_results(pending)
                    pending = {}
                    self.progress.emit(len(seen), total)
            process.wait()
            self.db_manager.set_verify_results(pending)
            self.progress.emit(len(seen), total)
        finally:
            if process.stdout is not None:
                process.stdout.close()
            self._process = None
        return last_line
