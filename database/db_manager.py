import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Set
from core.favorites_file import FAVORITES_FILE_HASH_KEY, write_favorites_file
from utils.path_helper import PathHelper
from utils.logger import get_logger
log = get_logger(__name__)

# Condición SQL: el zip del juego padre (parent_rom) existe en roms/.
PARENT_PRESENT_SQL = "parent_rom IN (SELECT rom_name FROM games WHERE has_rom = 1)"

class DatabaseManager:
    """
    Gestor de base de datos SQLite (mame_cache.db) para almacenamiento de metadatos,
    caché de ROMs, favoritos, listas personalizadas y estadísticas de juego.
    """
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or PathHelper.get_db_path()
        self.favorites_export_paused = False
        self.init_db()

    def get_connection(self) -> sqlite3.Connection:
        """Abre una conexión. El llamador debe cerrarla si no usa connection()."""
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Gestiona commit/rollback y garantiza el cierre incluso ante errores."""
        conn = self.get_connection()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_db(self):
        """Crea las tablas e índices necesarios si no existen."""
        with self.connection() as conn:
            cursor = conn.cursor()
            cursor.execute("PRAGMA journal_mode = WAL")

            # Tabla principal de juegos
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS games (
                    rom_name TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    year TEXT,
                    manufacturer TEXT,
                    genre TEXT,
                    driver_status TEXT,
                    driver TEXT,
                    is_clone BOOLEAN DEFAULT 0,
                    parent_rom TEXT,
                    has_rom BOOLEAN DEFAULT 0,
                    is_favorite BOOLEAN DEFAULT 0,
                    play_count INTEGER DEFAULT 0,
                    last_played DATETIME
                );
            """)

            # Índices de optimización de búsquedas
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_games_has_rom ON games(has_rom);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_games_favorite ON games(is_favorite);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_games_title ON games(title);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_games_manufacturer ON games(manufacturer);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_games_year ON games(year);")

            # Migración: valores "Desconocido" de versiones anteriores pasan a "Unknown".
            cursor.execute("UPDATE games SET year = 'Unknown' WHERE year = 'Desconocido'")
            cursor.execute("UPDATE games SET manufacturer = 'Unknown' WHERE manufacturer = 'Desconocido'")

            # Tabla de listas / carpetas personalizadas (compatibilidad con Favorites.ini)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS custom_folders (
                    folder_name TEXT NOT NULL,
                    rom_name TEXT NOT NULL,
                    PRIMARY KEY (folder_name, rom_name),
                    FOREIGN KEY (rom_name) REFERENCES games(rom_name) ON DELETE CASCADE
                );
            """)

            # Tabla de nombres de carpetas personalizadas (permite crear carpetas vacías)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS folders (
                    name TEXT PRIMARY KEY
                );
            """)

            # Estado interno de cachés, como la huella del core importado.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS app_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
            """)

            # Caché persistente de history.dat/mameinfo.dat. La firma evita
            # volver a parsear archivos que no han cambiado entre arranques.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS dat_sources (
                    filename TEXT PRIMARY KEY,
                    source_path TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    mtime_ns INTEGER NOT NULL
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS dat_entries (
                    filename TEXT NOT NULL,
                    rom_name TEXT NOT NULL,
                    content TEXT NOT NULL,
                    PRIMARY KEY (filename, rom_name)
                ) WITHOUT ROWID;
            """)

            conn.commit()

            self._migrate_schema(conn)

    def _migrate_schema(self, conn: sqlite3.Connection):
        """Agrega columnas faltantes a bases de datos creadas con un esquema anterior."""
        expected_columns = {
            "genre": "TEXT",
            "driver_status": "TEXT",
            "driver": "TEXT",
            "is_clone": "BOOLEAN DEFAULT 0",
            "parent_rom": "TEXT",
            "has_rom": "BOOLEAN DEFAULT 0",
            "is_favorite": "BOOLEAN DEFAULT 0",
            "play_count": "INTEGER DEFAULT 0",
            "last_played": "DATETIME",
            "play_time_seconds": "INTEGER DEFAULT 0",
            "verify_status": "TEXT",
            "rom_via_parent": "BOOLEAN DEFAULT 0",
        }

        existing_columns = {row["name"] for row in conn.execute("PRAGMA table_info(games)")}

        for column, definition in expected_columns.items():
            if column not in existing_columns:
                conn.execute(f"ALTER TABLE games ADD COLUMN {column} {definition};")

        conn.commit()

    def get_favorite_roms(self) -> Set[str]:
        """Incluye también ROMs de otras versiones del catálogo."""
        with self.connection() as conn:
            rows = conn.execute("""
                SELECT rom_name FROM custom_folders WHERE folder_name = 'Favorites'
                UNION
                SELECT rom_name FROM games WHERE is_favorite = 1
            """).fetchall()
            return {row["rom_name"] for row in rows}

    def replace_favorites(self, rom_names: Set[str]):
        """Sustituye la lista completa y sincroniza los juegos conocidos."""
        rom_names = {rom.strip().lower() for rom in rom_names if rom.strip()}
        with self.connection() as conn:
            conn.execute("UPDATE games SET is_favorite = 0")
            conn.execute("DELETE FROM custom_folders WHERE folder_name = 'Favorites'")
            conn.execute("INSERT OR IGNORE INTO folders (name) VALUES ('Favorites')")
            conn.executemany(
                "INSERT OR IGNORE INTO custom_folders (folder_name, rom_name) VALUES ('Favorites', ?)",
                ((rom,) for rom in sorted(rom_names)),
            )
            conn.executemany(
                "UPDATE games SET is_favorite = 1 WHERE rom_name = ?",
                ((rom,) for rom in sorted(rom_names)),
            )

    def set_favorite(self, rom_name: str, is_favorite: bool):
        """Marca o desmarca un juego como favorito en la BD y sincroniza con custom_folders."""
        with self.connection() as conn:
            conn.execute(
                "UPDATE games SET is_favorite = ? WHERE rom_name = ?",
                (1 if is_favorite else 0, rom_name)
            )
            if is_favorite:
                conn.execute(
                    "INSERT OR IGNORE INTO custom_folders (folder_name, rom_name) VALUES ('Favorites', ?)",
                    (rom_name,)
                )
            else:
                conn.execute(
                    "DELETE FROM custom_folders WHERE folder_name = 'Favorites' AND rom_name = ?",
                    (rom_name,)
                )
            conn.commit()
        
        self.export_favorites_ini()

    def export_favorites_ini(self, favorites_path: Optional[Path] = None):
        """Exporta todas las favoritas de forma atómica y registra su huella."""
        if self.favorites_export_paused:
            return
        try:
            fav_ini = favorites_path or (PathHelper.get_base_dir() / "folders" / "Favorites.ini")
            file_hash = write_favorites_file(fav_ini, self.get_favorite_roms())
            self.set_metadata(FAVORITES_FILE_HASH_KEY, file_hash)
        except Exception as e:
            log.error(f"Error exporting Favorites.ini: {e}")

    def get_custom_folders(self) -> List[str]:
        """Devuelve los nombres de las carpetas personalizadas creadas por el usuario."""
        with self.connection() as conn:
            rows = conn.execute("SELECT name FROM folders ORDER BY name COLLATE NOCASE").fetchall()
            return [row["name"] for row in rows]

    def create_custom_folder(self, folder_name: str) -> bool:
        """Crea una nueva carpeta personalizada (vacía) si no existe ya."""
        folder_name = folder_name.strip()
        if not folder_name:
            return False
        with self.connection() as conn:
            conn.execute("INSERT OR IGNORE INTO folders (name) VALUES (?)", (folder_name,))
            conn.commit()
        return True

    def add_rom_to_folder(self, folder_name: str, rom_name: str):
        """Agrega un rom a una carpeta personalizada (la crea si aún no existe)."""
        with self.connection() as conn:
            conn.execute("INSERT OR IGNORE INTO folders (name) VALUES (?)", (folder_name,))
            conn.execute(
                "INSERT OR IGNORE INTO custom_folders (folder_name, rom_name) VALUES (?, ?)",
                (folder_name, rom_name)
            )
            conn.commit()

    def get_roms_in_folder(self, folder_name: str) -> List[str]:
        """Devuelve los rom_name que pertenecen a una carpeta personalizada."""
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT rom_name FROM custom_folders WHERE folder_name = ?", (folder_name,)
            ).fetchall()
            return [row["rom_name"] for row in rows]

    def increment_play_count(self, rom_name: str):
        """Incrementa el contador de ejecuciones y registra la última fecha de partida."""
        with self.connection() as conn:
            conn.execute("""
                UPDATE games 
                SET play_count = play_count + 1, last_played = CURRENT_TIMESTAMP 
                WHERE rom_name = ?
            """, (rom_name,))
            conn.commit()

    def add_play_time(self, rom_name: str, seconds: int):
        """Suma el tiempo de una sesión de juego (en segundos)."""
        if seconds <= 0:
            return
        with self.connection() as conn:
            conn.execute(
                "UPDATE games SET play_time_seconds = COALESCE(play_time_seconds, 0) + ? "
                "WHERE rom_name = ?",
                (int(seconds), rom_name),
            )

    def get_game(self, rom_name: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM games WHERE rom_name = ?", (rom_name,)).fetchone()
            return dict(row) if row else None

    def set_verify_results(self, results: Dict[str, str]):
        """Guarda por lotes el resultado de `mame -verifyroms` (good/bestavailable/bad).

        Un clon sin archivo propio cuyo padre sí existe es jugable solo si MAME lo da por
        good/bestavailable; el escaneo (F5) no lo adivina.
        """
        if not results:
            return
        with self.connection() as conn:
            conn.executemany(
                "UPDATE games SET verify_status = ?, "
                "rom_via_parent = CASE WHEN has_rom = 0 "
                f"THEN (? AND is_clone = 1 AND {PARENT_PRESENT_SQL}) ELSE rom_via_parent END "
                "WHERE rom_name = ?",
                ((status, 0 if status == "bad" else 1, rom) for rom, status in results.items()),
            )

    def get_verify_candidates(self) -> List[str]:
        """Juegos que MAME podría ejecutar: con archivo propio o clones cuyo padre existe."""
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT rom_name FROM games WHERE has_rom = 1 "
                f"OR (is_clone = 1 AND {PARENT_PRESENT_SQL}) ORDER BY rom_name"
            ).fetchall()
        return [row["rom_name"] for row in rows]

    def clear_verify_results(self, rom_names: Iterable[str]) -> None:
        """Borra el veredicto de los juegos que MAME ya no lista (y su marca de ROM del padre)."""
        with self.connection() as conn:
            conn.executemany(
                "UPDATE games SET verify_status = NULL, rom_via_parent = 0 WHERE rom_name = ?",
                ((name,) for name in rom_names),
            )

    def has_games(self) -> bool:
        with self.connection() as conn:
            return conn.execute("SELECT 1 FROM games LIMIT 1").fetchone() is not None

    def get_all_games(self, filter_roms_exist: bool = False, favorite_only: bool = False) -> List[Dict[str, Any]]:
        """Obtiene la lista de juegos filtrada."""
        query = "SELECT * FROM games WHERE 1=1"
        params = []

        if filter_roms_exist:
            query += " AND has_rom = 1"
        if favorite_only:
            query += " AND is_favorite = 1"

        query += " ORDER BY title ASC"

        with self.connection() as conn:
            # Tuplas + zip es bastante más rápido que dict(sqlite3.Row) con 43.000 filas.
            conn.row_factory = None
            cursor = conn.execute(query, params)
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def get_manufacturers(self) -> List[str]:
        """Obtiene la lista de fabricantes únicos con más de 1 juego."""
        query = """
            SELECT manufacturer, COUNT(*) as cnt 
            FROM games 
            WHERE manufacturer IS NOT NULL AND manufacturer != '' AND manufacturer NOT IN ('Desconocido', 'Unknown')
            GROUP BY manufacturer 
            HAVING cnt >= 1 
            ORDER BY manufacturer ASC
        """
        with self.connection() as conn:
            cursor = conn.execute(query)
            return [row["manufacturer"] for row in cursor.fetchall()]

    def get_years(self) -> List[str]:
        """Obtiene la lista de años de lanzamiento únicos."""
        query = """
            SELECT DISTINCT year 
            FROM games 
            WHERE year IS NOT NULL AND year != '' AND year NOT IN ('Desconocido', 'Unknown')
            ORDER BY year DESC
        """
        with self.connection() as conn:
            cursor = conn.execute(query)
            return [row["year"] for row in cursor.fetchall()]

    def get_metadata(self, key: str) -> Optional[str]:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT value FROM app_metadata WHERE key = ?",
                (key,),
            ).fetchone()
            return row["value"] if row else None

    def set_metadata(self, key: str, value: str):
        with self.connection() as conn:
            conn.execute("""
                INSERT INTO app_metadata (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, (key, value))

    def get_dat_signature(self, filename: str) -> Optional[tuple]:
        """Devuelve (ruta, tamaño, mtime_ns) del DAT indexado, si existe."""
        with self.connection() as conn:
            row = conn.execute(
                "SELECT source_path, size, mtime_ns FROM dat_sources WHERE filename = ?",
                (filename,),
            ).fetchone()
            return tuple(row) if row else None

    def get_dat_info(self, filename: str, rom_name: str) -> Optional[str]:
        """Obtiene una entrada DAT concreta sin cargar el archivo completo en memoria."""
        with self.connection() as conn:
            row = conn.execute(
                "SELECT content FROM dat_entries WHERE filename = ? AND rom_name = ?",
                (filename, rom_name.lower()),
            ).fetchone()
            return row["content"] if row else None

    def replace_dat_entries(
        self,
        filename: str,
        source_path: Path,
        size: int,
        mtime_ns: int,
        entries: Dict[str, str],
    ):
        """Sustituye atómicamente la caché de un DAT tras parsearlo en segundo plano."""
        with self.connection() as conn:
            conn.execute("DELETE FROM dat_entries WHERE filename = ?", (filename,))
            conn.executemany(
                "INSERT INTO dat_entries (filename, rom_name, content) VALUES (?, ?, ?)",
                ((filename, rom, content) for rom, content in entries.items()),
            )
            conn.execute("""
                INSERT INTO dat_sources (filename, source_path, size, mtime_ns)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(filename) DO UPDATE SET
                    source_path = excluded.source_path,
                    size = excluded.size,
                    mtime_ns = excluded.mtime_ns
            """, (filename, str(source_path), size, mtime_ns))

    def clear_dat_entries(self, filename: str):
        """Elimina una caché cuyo archivo DAT ya no está disponible."""
        with self.connection() as conn:
            conn.execute("DELETE FROM dat_entries WHERE filename = ?", (filename,))
            conn.execute("DELETE FROM dat_sources WHERE filename = ?", (filename,))
