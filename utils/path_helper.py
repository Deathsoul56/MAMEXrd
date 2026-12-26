import sys
import os
from pathlib import Path
from typing import Dict, Optional

class PathHelper:
    """
    Gestor de rutas relativas y resolución de MAME para garantizar portabilidad.
    """
    _mame_executable_cache: Optional[Path] = None
    _mame_executable_resolved = False
    _dir_cache: Dict[str, Path] = {}

    @classmethod
    def invalidate_cache(cls):
        """Descarta rutas cacheadas tras cambiar la ubicación del ejecutable MAME."""
        cls._mame_executable_cache = None
        cls._mame_executable_resolved = False
        cls._dir_cache.clear()

    @staticmethod
    def get_base_dir() -> Path:
        """Retorna el directorio base del ejecutable o script."""
        main_module = sys.modules.get("__main__")
        if hasattr(main_module, "__compiled__"):
            # Nuitka --onefile se auto-extrae y reejecuta desde una carpeta temporal,
            # por lo que sys.executable no sirve aquí: usar el argv0 original del .exe.
            original_argv0 = getattr(main_module.__compiled__, "original_argv0", None)
            if original_argv0:
                return Path(original_argv0).resolve().parent
            return Path(sys.executable).resolve().parent
        if getattr(sys, 'frozen', False):
            return Path(sys.executable).parent
        # Modo desarrollo: usar la carpeta de main.py, no el cwd del proceso
        # (python main.py puede invocarse desde un cwd distinto al del repo).
        main_file = getattr(main_module, "__file__", None)
        if main_file:
            return Path(main_file).resolve().parent
        return Path(os.getcwd())

    @classmethod
    def get_mame_executable(cls) -> Optional[Path]:
        """
        Busca y devuelve la ruta al ejecutable mame.exe.
        1. Comprueba mamexrd.ini
        2. Comprueba ./mame.exe
        3. Comprueba carpetas de pruebas locales (MAME 0.289, MAME 0.289+GUI)

        El resultado se cachea para evitar releer el INI al resolver cada icono
        o imagen. ConfigManager invalida la caché cuando cambia la ruta.
        """
        if cls._mame_executable_resolved:
            cached = cls._mame_executable_cache
            if cached is None or cached.exists():
                return cached
            # El ejecutable pudo moverse o borrarse mientras la app estaba abierta.
            cls.invalidate_cache()

        # 1. Importación diferida para evitar ciclos
        from utils.config_manager import ConfigManager
        config = ConfigManager()
        saved_path = config.get_mame_path()
        if saved_path and saved_path.exists():
            cls._mame_executable_cache = saved_path
            cls._mame_executable_resolved = True
            return saved_path

        base = cls.get_base_dir()

        candidates = (
            base / "mame.exe",
            base / "MAME 0.289" / "mame.exe",
            base / "MAME 0.289+GUI" / "mame.exe",
        )
        cls._mame_executable_cache = next(
            (candidate for candidate in candidates if candidate.exists()),
            None,
        )
        cls._mame_executable_resolved = True
        return cls._mame_executable_cache

    @classmethod
    def get_dir(cls, folder_name: str) -> Path:
        """Devuelve la ruta a un subdirectorio específico (roms, snap, titles, etc.)."""
        cached = cls._dir_cache.get(folder_name)
        if cached is not None:
            return cached

        # Si mame.exe está en una subcarpeta (ej. MAME 0.289), usar el directorio del ejecutable
        mame_exe = cls.get_mame_executable()
        target = cls.get_base_dir() / folder_name
        if mame_exe:
            mame_target = mame_exe.parent / folder_name
            if mame_target.exists():
                target = mame_target

        cls._dir_cache[folder_name] = target
        return target

    @classmethod
    def ensure_dir(cls, folder_name: str) -> Path:
        """Garantiza la existencia de una carpeta local creando si no existe."""
        target = cls.get_dir(folder_name)
        target.mkdir(parents=True, exist_ok=True)
        return target

    @classmethod
    def get_db_path(cls) -> Path:
        """Devuelve la ruta a la base de datos de caché local."""
        return cls.get_base_dir() / "mame_cache.db"
