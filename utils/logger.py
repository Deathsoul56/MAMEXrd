"""Registro (log) rotativo de MAMEXrd.

Escribe en `logs/mamexrd.log` junto al ejecutable (1 MB x 3 copias). Si esa carpeta
no es escribible, usa la carpeta temporal del sistema. Los errores no capturados
se registran con su traza completa.
"""

import logging
import sys
import tempfile
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable, Optional

from utils.path_helper import PathHelper

LOG_DIR_NAME = "logs"
LOG_FILE_NAME = "mamexrd.log"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 3
_ROOT_LOGGER = "mamexrd"

_log_path: Optional[Path] = None
_crash_callback: Optional[Callable[[str], None]] = None


def get_logger(name: str = "") -> logging.Logger:
    """Devuelve un logger hijo de `mamexrd` (p. ej. get_logger(__name__))."""
    short = name.split(".", 1)[-1] if name and name != "__main__" else ""
    return logging.getLogger(f"{_ROOT_LOGGER}.{short}" if short else _ROOT_LOGGER)


def get_log_path() -> Optional[Path]:
    return _log_path


def _make_handler() -> RotatingFileHandler:
    candidates = (
        PathHelper.get_base_dir() / LOG_DIR_NAME,
        Path(tempfile.gettempdir()) / "mamexrd-logs",
    )
    last_error: Optional[Exception] = None
    for directory in candidates:
        try:
            directory.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                directory / LOG_FILE_NAME, maxBytes=MAX_BYTES,
                backupCount=BACKUP_COUNT, encoding="utf-8",
            )
            global _log_path
            _log_path = directory / LOG_FILE_NAME
            return handler
        except OSError as exc:
            last_error = exc
    raise OSError(f"No writable log folder: {last_error}")


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configura el log rotativo (idempotente) y devuelve el logger raíz de la app."""
    logger = logging.getLogger(_ROOT_LOGGER)
    if getattr(logger, "_mamexrd_configured", False):
        return logger

    logger.setLevel(level)
    logger.propagate = False
    formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    try:
        handler = _make_handler()
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    except OSError:
        pass  # sin archivo: los mensajes siguen yendo a la consola

    main_module = sys.modules.get("__main__")
    if not getattr(sys, "frozen", False) and not hasattr(main_module, "__compiled__"):
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        logger.addHandler(console)

    logger._mamexrd_configured = True  # type: ignore[attr-defined]
    return logger


def set_crash_callback(callback: Optional[Callable[[str], None]]) -> None:
    """Registra quién muestra el aviso al usuario cuando hay un error no capturado."""
    global _crash_callback
    _crash_callback = callback


def _handle_exception(exc_type, exc_value, exc_tb) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    details = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    get_logger().critical("Unhandled exception:\n%s", details)
    if _crash_callback:
        try:
            _crash_callback(details)
        except Exception:  # el aviso nunca debe provocar otro fallo
            get_logger().exception("Crash callback failed")


def install_excepthooks() -> None:
    """Registra los errores no capturados del hilo principal y de los hilos Python."""
    sys.excepthook = _handle_exception

    def thread_hook(args):
        _handle_exception(args.exc_type, args.exc_value, args.exc_traceback)

    threading.excepthook = thread_hook
