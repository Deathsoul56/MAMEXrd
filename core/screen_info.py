import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Optional, Set

from PyQt6.QtCore import QThread, pyqtSignal

from utils.path_helper import PathHelper
from utils.logger import get_logger

log = get_logger(__name__)

QUERY_TIMEOUT_SECONDS = 10


def clean_bytes_to_text(raw_bytes: bytes) -> str:
    """Elimina caracteres nulos a nivel de byte antes de decodificar a texto."""
    if not raw_bytes:
        return ""
    if raw_bytes.startswith(b"\xff\xfe") or raw_bytes.startswith(b"\xfe\xff"):
        text = raw_bytes.decode("utf-16", errors="ignore")
    else:
        text = raw_bytes.replace(b"\x00", b"").decode("utf-8", errors="ignore")
    return text.replace("\x00", "")


def get_screen_display_info(rom_name: str, mame_executable: Optional[Path] = None) -> Optional[Dict[str, int]]:
    """
    Ejecuta `mame.exe -listxml <rom_name>` (consulta puntual, no abre ventana de juego)
    y devuelve la resolución/rotación real de la primera pantalla, ej.
    {"width": 384, "height": 224, "rotate": 0}, o None si no se pudo determinar.

    Bloquea hasta QUERY_TIMEOUT_SECONDS: desde la interfaz usar ScreenInfoThread.
    """
    mame_exe = mame_executable or PathHelper.get_mame_executable()
    if not mame_exe or not mame_exe.exists():
        return None
    try:
        result = subprocess.run(
            [str(mame_exe), "-listxml", rom_name], capture_output=True, timeout=QUERY_TIMEOUT_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        root = ET.fromstring(clean_bytes_to_text(result.stdout))
        display = root.find("./machine/display")
        if display is None:
            return None
        return {
            "width": int(display.get("width", 0)),
            "height": int(display.get("height", 0)),
            "rotate": int(display.get("rotate", 0)),
        }
    except Exception as exc:
        log.warning("Could not read screen info for '%s': %s", rom_name, exc)
        return None


# Se mantienen referencias hasta que el hilo termina, aunque el diálogo que lo pidió ya
# se haya cerrado (destruir un QThread en ejecución aborta el proceso).
_running_threads: Set["ScreenInfoThread"] = set()


class ScreenInfoThread(QThread):
    """Consulta la pantalla de una ROM sin bloquear la interfaz."""

    info_ready = pyqtSignal(object)  # dict | None

    def __init__(self, rom_name: str):
        super().__init__()
        self.rom_name = rom_name

    def start_detached(self) -> None:
        _running_threads.add(self)
        self.finished.connect(lambda: _running_threads.discard(self))
        self.start()

    def run(self) -> None:
        self.info_ready.emit(get_screen_display_info(self.rom_name))
