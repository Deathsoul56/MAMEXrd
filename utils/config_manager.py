import configparser
import base64
from pathlib import Path
from typing import List, Optional, Tuple
from utils.path_helper import PathHelper
from utils.logger import get_logger
log = get_logger(__name__)

class ConfigManager:
    """
    Gestor de configuración mamexrd.ini para guardar la ruta del ejecutable MAME,
    carpetas de medios, preferencias visuales y estado de las ventanas.
    """
    INI_FILENAME = "mamexrd.ini"

    def __init__(self):
        self.ini_path = PathHelper.get_base_dir() / self.INI_FILENAME
        self.config = configparser.ConfigParser()
        self.load_config()

    def load_config(self):
        """Carga el archivo .ini o crea una configuración por defecto."""
        if self.ini_path.exists():
            try:
                self.config.read(self.ini_path, encoding="utf-8")
            except Exception as e:
                log.error(f"Error reading {self.ini_path}: {e}")

        if "General" not in self.config:
            self.config["General"] = {}

    def save_config(self):
        """Guarda la configuración actual en el disco."""
        try:
            with open(self.ini_path, "w", encoding="utf-8") as f:
                self.config.write(f)
        except Exception as e:
            log.error(f"Error saving {self.ini_path}: {e}")

    def get_mame_path(self) -> Optional[Path]:
        """Obtiene la ruta guardada de mame.exe."""
        raw_path = self.config.get("General", "mame_binary", fallback="")
        if raw_path:
            p = Path(raw_path)
            if not p.is_absolute():
                p = PathHelper.get_base_dir() / p
            if p.exists():
                return p
        return None

    def set_mame_path(self, path: Path):
        """Guarda una ruta relativa si MAME está dentro de la carpeta portable."""
        from utils.path_helper import PathHelper

        resolved = path.resolve()
        try:
            saved_path = resolved.relative_to(PathHelper.get_base_dir().resolve())
        except ValueError:
            saved_path = resolved
        self.config["General"]["mame_binary"] = str(saved_path)
        self.save_config()

        # Las rutas derivadas del ejecutable anterior ya no son válidas.
        PathHelper.invalidate_cache()

    def get_theme(self) -> str:
        """Obtiene el id del tema visual guardado (vacío si nunca se eligió uno)."""
        return self.config.get("General", "theme", fallback="")

    def set_theme(self, theme_id: str):
        """Guarda el id del tema visual elegido."""
        self.config["General"]["theme"] = theme_id
        self.save_config()

    def get_window_geometry(self) -> Optional[bytes]:
        """Obtiene la geometría (posición/tamaño) guardada de la ventana principal."""
        raw = self.config.get("Window", "geometry", fallback="")
        if raw:
            try:
                return base64.b64decode(raw)
            except Exception:
                return None
        return None

    def set_window_geometry(self, data: bytes):
        """Guarda la geometría (posición/tamaño) de la ventana principal."""
        if "Window" not in self.config:
            self.config["Window"] = {}
        self.config["Window"]["geometry"] = base64.b64encode(data).decode("ascii")
        self.save_config()

    def get_window_state(self) -> Optional[bytes]:
        """Obtiene el estado guardado de docks/toolbars de la ventana principal."""
        raw = self.config.get("Window", "state", fallback="")
        if raw:
            try:
                return base64.b64decode(raw)
            except Exception:
                return None
        return None

    def set_window_state(self, data: bytes):
        """Guarda el estado de docks/toolbars de la ventana principal."""
        if "Window" not in self.config:
            self.config["Window"] = {}
        self.config["Window"]["state"] = base64.b64encode(data).decode("ascii")
        self.save_config()

    def get_last_category(self) -> Tuple[str, str]:
        """Obtiene la última categoría del Folder List seleccionada (para restaurarla al abrir)."""
        filter_type = self.config.get("State", "last_category_type", fallback="all")
        filter_value = self.config.get("State", "last_category_value", fallback="")
        return filter_type, filter_value

    def set_last_category(self, filter_type: str, filter_value: str):
        """Guarda la última categoría del Folder List seleccionada."""
        if "State" not in self.config:
            self.config["State"] = {}
        self.config["State"]["last_category_type"] = filter_type
        self.config["State"]["last_category_value"] = filter_value
        self.save_config()

    def get_table_column_widths(self) -> List[int]:
        raw = self.config.get("Table", "column_widths", fallback="")
        if not raw:
            return []
        try:
            widths = [int(value.strip()) for value in raw.split(",")]
            return widths if all(width >= 45 for width in widths) else []
        except ValueError:
            return []

    def set_table_column_widths(self, widths: List[int]):
        if "Table" not in self.config:
            self.config["Table"] = {}
        self.config["Table"]["column_widths"] = ",".join(str(width) for width in widths)
        self.save_config()

    def get_hidden_columns(self) -> List[int]:
        raw = self.config.get("Table", "hidden_columns", fallback="")
        try:
            return [int(value) for value in raw.split(",") if value.strip()]
        except ValueError:
            return []

    def set_hidden_columns(self, columns: List[int]):
        if "Table" not in self.config:
            self.config["Table"] = {}
        self.config["Table"]["hidden_columns"] = ",".join(str(c) for c in columns)
        self.save_config()

    def get_hide_clones(self) -> bool:
        return self.config.getboolean("Table", "hide_clones", fallback=False)

    def set_hide_clones(self, hide: bool):
        if "Table" not in self.config:
            self.config["Table"] = {}
        self.config["Table"]["hide_clones"] = "true" if hide else "false"
        self.save_config()

    def get_grid_view(self) -> bool:
        return self.config.getboolean("Table", "grid_view", fallback=False)

    def set_grid_view(self, enabled: bool):
        if "Table" not in self.config:
            self.config["Table"] = {}
        self.config["Table"]["grid_view"] = "true" if enabled else "false"
        self.save_config()

    def get_expanded_roms(self) -> List[str]:
        raw = self.config.get("Table", "expanded_roms", fallback="")
        return [name.strip() for name in raw.split(",") if name.strip()]

    def set_expanded_roms(self, rom_names: List[str]):
        if "Table" not in self.config:
            self.config["Table"] = {}
        self.config["Table"]["expanded_roms"] = ",".join(rom_names)
        self.save_config()

    def get_last_media_tab(self) -> int:
        """Obtiene el índice de la última pestaña activa del panel Title/Media."""
        return self.config.getint("State", "last_media_tab", fallback=0)

    def set_last_media_tab(self, index: int):
        """Guarda el índice de la pestaña activa del panel Title/Media."""
        if "State" not in self.config:
            self.config["State"] = {}
        self.config["State"]["last_media_tab"] = str(index)
        self.save_config()
