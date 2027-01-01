import shutil
from pathlib import Path
from typing import Callable, Optional, Set

from core.favorites_file import (
    FAVORITES_FILE_HASH_KEY,
    FavoritesFormatError,
    read_favorites_file,
    write_favorites_file,
)
from database.db_manager import DatabaseManager
from utils.path_helper import PathHelper
from utils.logger import get_logger
log = get_logger(__name__)


class FavoritesSyncManager:
    """Sincroniza SQLite y Favorites.ini sin sobrescribir conflictos."""

    def __init__(self, db_manager: DatabaseManager, favorites_path: Optional[Path] = None):
        self.db_manager = db_manager
        self.favorites_path = favorites_path or (
            PathHelper.get_base_dir() / "folders" / "Favorites.ini"
        )
        self.last_error = ""

    def sync(self, conflict_resolver: Callable[[Set[str], Set[str]], str]) -> str:
        self.last_error = ""
        file_exists = self.favorites_path.is_file()
        file_roms: Set[str] = set()
        file_hash = None
        if file_exists:
            try:
                file_roms, file_hash = read_favorites_file(self.favorites_path)
            except FavoritesFormatError as exc:
                self.last_error = str(exc)
                return self._discard_invalid_file()
            except OSError as exc:
                self.db_manager.favorites_export_paused = True
                self.last_error = str(exc)
                log.error(f"Could not read Favorites.ini: {exc}")
                return "deferred"

        db_roms = self.db_manager.get_favorite_roms()
        last_file_hash = self.db_manager.get_metadata(FAVORITES_FILE_HASH_KEY)

        if file_exists and file_roms == db_roms:
            self.db_manager.favorites_export_paused = False
            # Una edición de formato sin cambios en la lista no es un conflicto.
            if file_hash != last_file_hash:
                self.db_manager.set_metadata(FAVORITES_FILE_HASH_KEY, file_hash)
            return "unchanged"

        if not file_exists:
            self.db_manager.favorites_export_paused = False
            if db_roms:
                self.db_manager.export_favorites_ini(self.favorites_path)
                return "exported"
            return "unchanged"

        # Primera importación en una instalación sin favoritos internos.
        if last_file_hash is None and not db_roms:
            self.db_manager.replace_favorites(file_roms)
            self.db_manager.favorites_export_paused = False
            self.db_manager.export_favorites_ini(self.favorites_path)
            return "imported"

        choice = conflict_resolver(set(db_roms), set(file_roms))
        if choice not in {"merge", "file", "app"}:
            self.db_manager.favorites_export_paused = True
            return "deferred"

        try:
            self._create_backups(db_roms)
        except OSError as exc:
            self.db_manager.favorites_export_paused = True
            log.error(f"Could not create the backups: {exc}")
            return "deferred"

        if choice in {"file", "merge"}:
            selected = file_roms if choice == "file" else db_roms | file_roms
            self.db_manager.replace_favorites(selected)

        self.db_manager.favorites_export_paused = False
        self.db_manager.export_favorites_ini(self.favorites_path)
        return {"merge": "merged", "file": "imported", "app": "exported"}[choice]

    def _discard_invalid_file(self) -> str:
        """Conserva el archivo defectuoso y restaura la última lista válida."""
        invalid_path = self.favorites_path.with_name("Favorites.invalid.ini")
        try:
            shutil.copy2(self.favorites_path, invalid_path)
        except OSError as exc:
            self.db_manager.favorites_export_paused = True
            self.last_error = f"{self.last_error}\nCould not back up the file: {exc}"
            return "deferred"

        self.db_manager.favorites_export_paused = False
        self.db_manager.export_favorites_ini(self.favorites_path)
        return "invalid_discarded"

    def _create_backups(self, db_roms: Set[str]):
        backup_path = self.favorites_path.with_name("Favorites.backup.ini")
        shutil.copy2(self.favorites_path, backup_path)
        app_backup_path = self.favorites_path.with_name("Favorites.mamexrd-backup.ini")
        write_favorites_file(app_backup_path, db_roms)
