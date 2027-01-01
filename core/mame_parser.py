import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Dict, Any, Optional
from utils.path_helper import PathHelper
from database.db_manager import DatabaseManager
from utils.logger import get_logger
log = get_logger(__name__)

def clean_bytes_to_text(raw_bytes: bytes) -> str:
    """Elimina caracteres nulos a nivel de byte antes de decodificar a texto."""
    if not raw_bytes:
        return ""
    if raw_bytes.startswith(b'\xff\xfe') or raw_bytes.startswith(b'\xfe\xff'):
        text = raw_bytes.decode("utf-16", errors="ignore")
    else:
        clean_b = raw_bytes.replace(b'\x00', b'')
        text = clean_b.decode("utf-8", errors="ignore")
    return text.replace('\x00', '')

def get_screen_display_info(rom_name: str, mame_executable: Optional[Path] = None) -> Optional[Dict[str, int]]:
    """
    Ejecuta `mame.exe -listxml <rom_name>` (consulta puntual y rápida, no abre ventana
    de juego) y devuelve la resolución/rotación real de la primera pantalla, ej.
    {"width": 384, "height": 224, "rotate": 0}, o None si no se pudo determinar.
    """
    mame_exe = mame_executable or PathHelper.get_mame_executable()
    if not mame_exe or not mame_exe.exists():
        return None
    try:
        result = subprocess.run(
            [str(mame_exe), "-listxml", rom_name], capture_output=True, timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW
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
    except Exception:
        return None

class MAMEInfoParser:
    """
    Parser oficial de metadatos de MAME.
    Utiliza mame.exe (-listfull y -listxml) para obtener títulos exactos,
    años de lanzamiento, desarrolladores, relaciones de clones y estado de los drivers.
    """
    def __init__(self, mame_executable: Optional[Path] = None, db_manager: Optional[DatabaseManager] = None):
        self.mame_exe = mame_executable or PathHelper.get_mame_executable()
        if not self.mame_exe.exists():
            local_dev_mame = PathHelper.get_base_dir() / "MAME 0.289" / "mame.exe"
            if local_dev_mame.exists():
                self.mame_exe = local_dev_mame

        self.db_manager = db_manager or DatabaseManager()

    def update_titles_from_listfull(self, rom_list: Optional[List[str]] = None) -> int:
        """
        Ejecuta `mame.exe -listfull` para obtener títulos limpios y oficiales de las ROMs.
        """
        if not self.mame_exe.exists():
            log.error(f"mame.exe not found at: {self.mame_exe}")
            return 0

        cmd = [str(self.mame_exe), "-listfull"]
        if rom_list:
            cmd.extend(rom_list[:200])

        try:
            result = subprocess.run(cmd, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode != 0:
                return 0

            stdout_text = clean_bytes_to_text(result.stdout)

            updates = []
            for line in stdout_text.splitlines():
                line_str = line.strip()
                if not line_str or line_str.startswith("Name:") or line_str.startswith("----"):
                    continue
                
                parts = line_str.split(maxsplit=1)
                if len(parts) == 2:
                    rom_name = parts[0].strip().lower()
                    description = parts[1].strip().strip('"')
                    updates.append((description, rom_name))

            if updates:
                with self.db_manager.connection() as conn:
                    conn.executemany(
                        "UPDATE games SET title = ? WHERE rom_name = ?",
                        updates
                    )
                    conn.commit()
                log.info(f"Titles updated for {len(updates)} games via -listfull.")
                return len(updates)

        except Exception as e:
            import traceback
            log.error(f"Exception in update_titles_from_listfull: {e}")
            traceback.print_exc()

        return 0

    def update_metadata_from_listxml(self, rom_list: List[str]) -> int:
        """
        Ejecuta `mame.exe -listxml <roms>` para extraer año, fabricante, clones y driver status.
        """
        if not self.mame_exe.exists() or not rom_list:
            return 0

        batch_size = 100
        total_updated = 0

        for i in range(0, len(rom_list), batch_size):
            chunk = rom_list[i:i + batch_size]
            cmd = [str(self.mame_exe), "-listxml"] + chunk

            try:
                result = subprocess.run(cmd, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                if result.returncode != 0 or not result.stdout:
                    continue

                xml_clean = clean_bytes_to_text(result.stdout)
                root = ET.fromstring(xml_clean)
                updates = []

                for machine in root.findall("machine"):
                    rom_name = machine.get("name", "").lower()
                    is_clone = 1 if "cloneof" in machine.attrib else 0
                    parent_rom = machine.get("cloneof", "")

                    desc_elem = machine.find("description")
                    title = desc_elem.text if desc_elem is not None else rom_name

                    year_elem = machine.find("year")
                    year = year_elem.text if year_elem is not None else "Unknown"

                    manuf_elem = machine.find("manufacturer")
                    manufacturer = manuf_elem.text if manuf_elem is not None else "Unknown"

                    driver_elem = machine.find("driver")
                    driver_status = driver_elem.get("status", "good") if driver_elem is not None else "good"

                    updates.append((
                        title,
                        year,
                        manufacturer,
                        driver_status,
                        is_clone,
                        parent_rom,
                        rom_name
                    ))

                if updates:
                    with self.db_manager.connection() as conn:
                        conn.executemany("""
                            UPDATE games 
                            SET title = ?, year = ?, manufacturer = ?, driver_status = ?, is_clone = ?, parent_rom = ?
                            WHERE rom_name = ?
                        """, updates)
                        conn.commit()
                    total_updated += len(updates)

            except Exception as e:
                log.error(f"Exception parsing XML for batch {i}: {e}")

        log.info(f"Full XML metadata updated for {total_updated} games.")
        return total_updated
