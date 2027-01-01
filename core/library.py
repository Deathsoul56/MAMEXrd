"""Categorías del Folder List: definición única y filtrado de la lista de juegos (sin Qt)."""
from typing import Any, Callable, Dict, Iterable, List, NamedTuple, Optional

from utils.game_regions import REGION_DEFINITIONS, get_region_label, get_regions_for_title
from utils.game_state import is_playable

Game = Dict[str, Any]

RECENT_LIMIT = 20


class Category(NamedTuple):
    text: str   # texto en el árbol del Folder List
    type: str
    value: str
    label: str  # nombre en la barra de estado ("N games in '<label>'")


MAIN_CATEGORIES = (
    Category("All Arcades", "all", "", "All"),
    Category("Available Arcades", "available", "1", "Available"),
    Category("Available Arcades (With Clones)", "available", "playable", "Available (With Clones)"),
    Category("Unavailable Arcades", "available", "0", "Unavailable"),
    Category("Favorites", "favorite", "1", "Favorites"),
)

STATUS_CATEGORIES = (
    Category("Working", "status", "good", "Working"),
    Category("Not Working", "status", "preliminary", "Not Working"),
    Category("Originals", "clone", "0", "Originals"),
    Category("Clones", "clone", "1", "Clones"),
)

USAGE_CATEGORIES = (
    Category("Recently Played", "usage", "recent", "Recently Played"),
    Category("Most Played", "usage", "most_played", "Most Played"),
    Category("Never Played", "usage", "never_played", "Never Played"),
)

# Carpetas de uso desactivadas: el código se conserva pero no se muestran al usuario.
DISABLED_USAGE_FOLDERS = ("most_played",)

VERIFY_CATEGORIES = (
    Category("Good", "verify", "good", "Verified: Good"),
    Category("Best Available", "verify", "bestavailable", "Verified: Best Available"),
    Category("Bad", "verify", "bad", "Verified: Bad"),
)

_LABELS = {
    (c.type, c.value): c.label
    for group in (MAIN_CATEGORIES, STATUS_CATEGORIES, USAGE_CATEGORIES, VERIFY_CATEGORIES)
    for c in group
}

# Categorías cuyo valor es el propio nombre que se muestra (fabricante, año, carpeta personalizada).
_VALUE_LABEL_TYPES = ("manufacturer", "year", "custom_folder")


def category_label(filter_type: str, filter_value: str) -> str:
    if filter_type in _VALUE_LABEL_TYPES:
        return filter_value
    if filter_type == "region":
        return get_region_label(filter_value)
    return _LABELS.get((filter_type, filter_value), filter_value or filter_type)


def region_categories() -> List[Category]:
    return [Category(label, "region", code, label) for code, label, _ in REGION_DEFINITIONS]


def usage_games(games: Iterable[Game], kind: str) -> List[Game]:
    games = list(games)
    played = [g for g in games if (g.get("play_count") or 0) > 0]
    if kind == "recent":
        played.sort(key=lambda g: str(g.get("last_played") or ""), reverse=True)
        return played[:RECENT_LIMIT]
    if kind == "most_played":
        return played
    if kind == "never_played":
        return [g for g in games if not (g.get("play_count") or 0) and is_playable(g)]
    return []


def category_games(
    games: List[Game],
    filter_type: str,
    filter_value: str,
    folder_roms: Optional[Callable[[str], Iterable[str]]] = None,
) -> List[Game]:
    """Juegos de una categoría del Folder List. `folder_roms(nombre)` resuelve las carpetas personalizadas."""
    if filter_type == "available":
        if filter_value == "playable":
            return [g for g in games if is_playable(g)]
        if filter_value == "0":
            return [g for g in games if not is_playable(g)]
        return [g for g in games if g.get("has_rom")]
    if filter_type == "favorite":
        return [g for g in games if g.get("is_favorite") == 1]
    if filter_type == "manufacturer":
        needle = filter_value.lower()
        return [g for g in games if needle in g.get("manufacturer", "").lower()]
    if filter_type == "year":
        return [g for g in games if g.get("year") == filter_value]
    if filter_type == "region":
        return [
            g for g in games
            if filter_value in (g.get("_regions") or get_regions_for_title(g.get("title", "")))
        ]
    if filter_type == "status":
        return [g for g in games if g.get("driver_status") == filter_value]
    if filter_type == "clone":
        wanted = int(filter_value)
        return [g for g in games if g.get("is_clone") == wanted]
    if filter_type == "custom_folder":
        roms = set(folder_roms(filter_value)) if folder_roms else set()
        return [g for g in games if g.get("rom_name") in roms]
    if filter_type == "usage":
        return usage_games(games, filter_value)
    if filter_type == "verify":
        return [g for g in games if g.get("verify_status") == filter_value]
    return games
