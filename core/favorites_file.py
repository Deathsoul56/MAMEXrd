import hashlib
import os
import re
from pathlib import Path
from typing import Set, Tuple


FAVORITES_FILE_HASH_KEY = "favorites_ini_sha256"
_ROM_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_SETTINGS_LINE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*\s+\S+$")
_VALID_SECTIONS = {"FOLDER_SETTINGS", "ROOT_FOLDER"}


class FavoritesFormatError(ValueError):
    """El INI contiene texto que no puede representar una lista de ROMs."""


def serialize_favorites(rom_names) -> bytes:
    lines = [
        "[FOLDER_SETTINGS]",
        "RootFolderIcon golden",
        "SubFolderIcon cust2",
        "",
        "[ROOT_FOLDER]",
    ]
    lines.extend(sorted({rom.strip().lower() for rom in rom_names if rom.strip()}))
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def write_favorites_file(path: Path, rom_names) -> str:
    """Escribe el INI atómicamente y devuelve el hash del contenido."""
    data = serialize_favorites(rom_names)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary_path.write_bytes(data)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    return hashlib.sha256(data).hexdigest()


def read_favorites_file(path: Path) -> Tuple[Set[str], str]:
    """Lee el formato MAME y también una lista simple de ROMs por línea."""
    raw = path.read_bytes()
    file_hash = hashlib.sha256(raw).hexdigest()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace")
    else:
        text = raw.replace(b"\x00", b"").decode("utf-8-sig", errors="replace")

    lines = text.replace("\x00", "").splitlines()
    has_root_section = any(line.strip().upper() == "[ROOT_FOLDER]" for line in lines)
    section = ""
    rom_names: Set[str] = set()

    for line_number, line in enumerate(lines, start=1):
        value = line.strip()
        if not value or value.startswith(("#", ";")):
            continue
        if value.startswith("[") or value.endswith("]"):
            if not (value.startswith("[") and value.endswith("]")):
                raise FavoritesFormatError(f"Línea {line_number}: sección mal formada.")
            section = value[1:-1].strip().upper()
            if section not in _VALID_SECTIONS:
                raise FavoritesFormatError(f"Línea {line_number}: sección desconocida [{section}].")
            continue

        if has_root_section:
            if section == "ROOT_FOLDER":
                if not _ROM_NAME_RE.fullmatch(value):
                    raise FavoritesFormatError(
                        f"Línea {line_number}: nombre de ROM inválido '{value}'."
                    )
                rom_names.add(value.lower())
            elif not _SETTINGS_LINE_RE.fullmatch(value):
                raise FavoritesFormatError(
                    f"Línea {line_number}: configuración inválida '{value}'."
                )
        elif not section:
            # Formato manual sencillo: una ROM por línea, sin secciones.
            if not _ROM_NAME_RE.fullmatch(value):
                raise FavoritesFormatError(
                    f"Línea {line_number}: texto inválido '{value}'."
                )
            rom_names.add(value.lower())
        elif not _SETTINGS_LINE_RE.fullmatch(value):
            raise FavoritesFormatError(
                f"Línea {line_number}: configuración inválida '{value}'."
            )

    return rom_names, file_hash
