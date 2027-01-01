from typing import Any, Dict, List

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from database.db_manager import DatabaseManager
from utils.game_regions import get_regions_for_title
from utils.logger import get_logger

log = get_logger(__name__)


def load_games(db_manager: DatabaseManager) -> List[Dict[str, Any]]:
    """Lee el catálogo completo y añade a cada juego sus regiones (`_regions`)."""
    games = db_manager.get_all_games()
    for game in games:
        game["_regions"] = get_regions_for_title(game.get("title", ""))
    return games


class GameLoadSignals(QObject):
    loaded = pyqtSignal(int, object)  # (generación, lista de juegos)
    failed = pyqtSignal(int, str)     # (generación, mensaje)


class GameLoadTask(QRunnable):
    """Carga el catálogo fuera del hilo de la interfaz (43.000 filas tardan cientos de ms)."""

    def __init__(self, db_manager: DatabaseManager, generation: int):
        super().__init__()
        self.db_manager = db_manager
        self.generation = generation
        self.signals = GameLoadSignals()

    def run(self) -> None:
        try:
            games = load_games(self.db_manager)
        except Exception as exc:
            log.exception("Could not load the game list")
            self.signals.failed.emit(self.generation, str(exc))
            return
        self.signals.loaded.emit(self.generation, games)
