import os
from pathlib import Path
from typing import Set
from PyQt6.QtCore import QThread, pyqtSignal
from utils.path_helper import PathHelper
from utils.logger import get_logger
from database.db_manager import DatabaseManager, PARENT_PRESENT_SQL

log = get_logger(__name__)



class ROMScannerThread(QThread):
    """
    Hilo en segundo plano para escanear la carpeta roms/ y marcar en la BD
    qué ROMs existen localmente (.zip, .7z, .chd).

    Siempre termina emitiendo `scan_finished` (éxito) o `scan_error` (fallo),
    para que la interfaz nunca se quede esperando.
    """
    scan_finished = pyqtSignal(int)  # Emite el número de ROMs encontradas
    scan_error = pyqtSignal(str)     # Mensaje comprensible para el usuario

    def __init__(self, db_manager: DatabaseManager):
        super().__init__()
        self.db_manager = db_manager

    def run(self):
        try:
            roms_dir = PathHelper.get_dir("roms")
            if not roms_dir.is_dir():
                message = f"The ROMs folder was not found:\n{roms_dir}"
                log.warning(message.replace("\n", " "))
                self.scan_error.emit(message)
                return

            existing_roms, skipped = self._collect_roms(roms_dir)
            self._update_database(existing_roms)
        except PermissionError as exc:
            log.exception("Scan failed: permission denied")
            self.scan_error.emit(f"Access to the ROMs folder was denied:\n{exc}")
            return
        except OSError as exc:
            log.exception("Scan failed: disk error")
            self.scan_error.emit(f"The ROMs folder could not be read:\n{exc}")
            return
        except Exception as exc:
            log.exception("Scan failed")
            self.scan_error.emit(f"The ROM scan failed unexpectedly:\n{exc}")
            return

        if skipped:
            log.warning("Scan skipped %d unreadable entries", skipped)
        log.info("Scan finished: %d ROMs found in %s", len(existing_roms), roms_dir)
        self.scan_finished.emit(len(existing_roms))

    @staticmethod
    def _collect_roms(roms_dir: Path) -> tuple[Set[str], int]:
        existing_roms: Set[str] = set()
        skipped = 0
        with os.scandir(roms_dir) as entries:
            for entry in entries:
                try:
                    if entry.is_file() and entry.name.lower().endswith((".zip", ".7z")):
                        existing_roms.add(Path(entry.name).stem.lower())
                    elif entry.is_dir():
                        # Directorios de CHD
                        existing_roms.add(entry.name.lower())
                except OSError:
                    skipped += 1  # un archivo ilegible no debe abortar todo el escaneo
        return existing_roms, skipped

    def _update_database(self, existing_roms: Set[str]) -> None:
        with self.db_manager.connection() as conn:
            conn.execute("UPDATE games SET has_rom = 0, rom_via_parent = 0")
            conn.executemany(
                "UPDATE games SET has_rom = 1 WHERE rom_name = ?",
                ((rom,) for rom in sorted(existing_roms)),
            )
            # El escaneo solo ve archivos. Que un clon sin zip propio corra con el de su padre
            # lo decide MAME (`-verifyroms`, que lanza la ventana tras el escaneo): aquí solo se
            # conserva el veredicto anterior hasta que termine la nueva verificación.
            conn.execute(
                "UPDATE games SET rom_via_parent = 1 "
                "WHERE has_rom = 0 AND is_clone = 1 AND verify_status IN ('good', 'bestavailable') "
                f"AND {PARENT_PRESENT_SQL}"
            )
            # Sin archivo propio ni del padre no hay resultado de verificación que conservar.
            conn.execute(
                "UPDATE games SET verify_status = NULL "
                f"WHERE has_rom = 0 AND NOT (is_clone = 1 AND {PARENT_PRESENT_SQL})"
            )
            conn.commit()
