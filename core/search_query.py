"""Consulta de búsqueda con filtros por campo para la barra de búsqueda.

Sintaxis (los términos se combinan con AND):

    metal slug              texto en título o nombre de ROM
    "street fighter"        frase exacta
    year:1995               año exacto; también 1990-1995, >1990, >=1990, <1995, <=1995, 199?
    mfr:capcom              fabricante (alias: manufacturer, maker)
    driver:cps2             driver / archivo fuente
    region:usa              región (World, USA, Japan, ...)
    status:working          estado del driver: good/working, imperfect, preliminary
    rom:sf2                 nombre de ROM (alias: name)
    title:"art of"          solo el título (alias: desc)
    clone:yes|no            es clon o no
    available:yes|no        tiene archivo de ROM propio (alias: have)
    playable:yes|no         se puede jugar: ROM propia o la del juego padre (clones)
    verified:good|bad|best  resultado de la verificación (alias: verify)
    fav:yes|no              favoritos (alias: favorite)
    played:yes|no           jugado alguna vez
    -término                niega cualquier término (p. ej. -clone:yes)

Un término incompleto (p. ej. `year:>`) se ignora mientras se escribe, para
que la tabla no parpadee vacía.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from utils.game_regions import get_region_label, get_regions_for_title
from utils.game_state import is_playable

FIELD_ALIASES: Dict[str, str] = {
    "year": "year", "y": "year",
    "mfr": "manufacturer", "manufacturer": "manufacturer", "maker": "manufacturer",
    "driver": "driver",
    "region": "region",
    "status": "status",
    "rom": "rom", "name": "rom",
    "title": "title", "desc": "title",
    "clone": "clone",
    "available": "available", "have": "available",
    "playable": "playable",
    "verified": "verified", "verify": "verified",
    "fav": "favorite", "favorite": "favorite",
    "played": "played",
}

SYNTAX_HELP = (
    "Search syntax (terms are combined with AND):\n"
    "  metal slug  -  text in the title or ROM name\n"
    "  \"street fighter\"  -  exact phrase\n"
    "  year:1995  -  also 1990-1995, >1990, <=1995, 199?\n"
    "  mfr:capcom  -  manufacturer\n"
    "  driver:cps2  -  driver / source file\n"
    "  region:usa  -  region\n"
    "  status:working  -  working, imperfect, preliminary\n"
    "  rom:sf2   title:\"art of\"  -  ROM name / title only\n"
    "  clone:no   available:yes   fav:yes   played:no\n"
    "  playable:yes  -  own ROM, or a clone that runs with its parent's ROM\n"
    "  verified:good|bad|best  -  ROM verification result\n"
    "  -clone:yes  -  prefix any term with - to negate it"
)

# Lista para el desplegable de la barra de búsqueda: (campo, descripción, valores predefinidos).
# Sin valores el filtro se inserta como "campo:" para que el usuario escriba el resto.
FILTER_SUGGESTIONS = (
    ("year", "Year (1995, 1990-1995, >1990, 199?)", ()),
    ("mfr", "Manufacturer (capcom, snk...)", ()),
    ("driver", "Driver / source file (cps2, neogeo...)", ()),
    ("region", "Region (usa, japan, world...)", ()),
    ("status", "Driver status", ("working", "imperfect", "preliminary")),
    ("rom", "ROM name", ()),
    ("title", "Title only", ()),
    ("clone", "Clones", ("yes", "no")),
    ("available", "Has its own ROM file", ("yes", "no")),
    ("playable", "Playable (own ROM or parent's)", ("yes", "no")),
    ("verified", "ROM verification result", ("good", "best", "bad")),
    ("fav", "Favorites", ("yes", "no")),
    ("played", "Played at least once", ("yes", "no")),
)

_TOKEN_RE = re.compile(r'(-)?(?:([A-Za-z]+):(?:"([^"]*)"|(\S*))|"([^"]*)"|(\S+))')
_TRUE = {"yes", "y", "true", "1", "on"}
_FALSE = {"no", "n", "false", "0", "off"}

Predicate = Callable[[Dict[str, Any]], bool]


@dataclass
class SearchQuery:
    text: str = ""
    predicates: List[Predicate] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.predicates

    def matches(self, game: Dict[str, Any]) -> bool:
        return all(predicate(game) for predicate in self.predicates)

    def filter(self, games: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if self.is_empty:
            return list(games)
        return [game for game in games if self.matches(game)]


def _text(game: Dict[str, Any], key: str) -> str:
    return str(game.get(key) or "").casefold()


def _year_number(game: Dict[str, Any]) -> Optional[int]:
    digits = "".join(ch for ch in str(game.get("year") or "") if ch.isdigit())
    return int(digits[:4]) if len(digits) >= 4 else None


def _year_predicate(value: str) -> Optional[Predicate]:
    value = value.strip()
    if not value:
        return None

    match = re.fullmatch(r"(\d{4})\s*-\s*(\d{4})", value)
    if match:
        low, high = sorted((int(match.group(1)), int(match.group(2))))

        def between(game):
            year = _year_number(game)
            return year is not None and low <= year <= high
        return between

    match = re.fullmatch(r"(>=|<=|>|<)\s*(\d{4})", value)
    if match:
        op, number = match.group(1), int(match.group(2))
        compare = {
            ">": lambda y: y > number, ">=": lambda y: y >= number,
            "<": lambda y: y < number, "<=": lambda y: y <= number,
        }[op]

        def compared(game):
            year = _year_number(game)
            return year is not None and compare(year)
        return compared

    if re.fullmatch(r"[\d?]{1,4}", value):
        prefix = value.split("?", 1)[0]
        return lambda game: str(game.get("year") or "").startswith(prefix)

    if re.fullmatch(r"[<>]=?", value):
        return None  # incompleto: se ignora mientras se escribe
    return lambda game: value.casefold() in _text(game, "year")


def _bool_value(value: str) -> Optional[bool]:
    lowered = value.strip().casefold()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    return None


def _flag_predicate(getter: Callable[[Dict[str, Any]], bool], value: str) -> Optional[Predicate]:
    wanted = _bool_value(value)
    if wanted is None:
        return None
    return lambda game: getter(game) == wanted


def _region_predicate(value: str) -> Optional[Predicate]:
    needle = value.strip().casefold()
    if not needle:
        return None

    def has_region(game):
        regions = game.get("_regions") or get_regions_for_title(game.get("title", ""))
        return any(
            needle in code.casefold() or needle in get_region_label(code).casefold()
            for code in regions
        )
    return has_region


def _status_predicate(value: str) -> Optional[Predicate]:
    needle = value.strip().casefold()
    if not needle:
        return None
    needle = {"working": "good", "ok": "good"}.get(needle, needle)
    return lambda game: _text(game, "driver_status").startswith(needle)


def _verified_predicate(value: str) -> Optional[Predicate]:
    needle = value.strip().casefold().replace(" ", "")
    if not needle:
        return None
    needle = {"ok": "good", "best": "bestavailable", "best available": "bestavailable"}.get(needle, needle)
    return lambda game: _text(game, "verify_status").replace(" ", "").startswith(needle)


def _substring_predicate(key: str, value: str) -> Optional[Predicate]:
    needle = value.strip().casefold()
    if not needle:
        return None
    return lambda game: needle in _text(game, key)


def _field_predicate(field_name: str, value: str) -> Optional[Predicate]:
    if field_name == "year":
        return _year_predicate(value)
    if field_name == "manufacturer":
        return _substring_predicate("manufacturer", value)
    if field_name == "driver":
        return _substring_predicate("driver", value)
    if field_name == "rom":
        return _substring_predicate("rom_name", value)
    if field_name == "title":
        return _substring_predicate("title", value)
    if field_name == "region":
        return _region_predicate(value)
    if field_name == "status":
        return _status_predicate(value)
    if field_name == "verified":
        return _verified_predicate(value)
    if field_name == "clone":
        return _flag_predicate(lambda g: bool(g.get("is_clone")), value)
    if field_name == "available":
        return _flag_predicate(lambda g: bool(g.get("has_rom")), value)
    if field_name == "playable":
        return _flag_predicate(is_playable, value)
    if field_name == "favorite":
        return _flag_predicate(lambda g: bool(g.get("is_favorite")), value)
    if field_name == "played":
        return _flag_predicate(lambda g: (g.get("play_count") or 0) > 0, value)
    return None


def _plain_predicate(value: str) -> Optional[Predicate]:
    needle = value.strip().casefold()
    if not needle:
        return None
    return lambda game: needle in _text(game, "rom_name") or needle in _text(game, "title")


def parse_query(text: str) -> SearchQuery:
    """Convierte el texto de la barra en un SearchQuery listo para filtrar."""
    predicates: List[Predicate] = []
    for match in _TOKEN_RE.finditer(text or ""):
        negate, field_name, field_quoted, field_bare, quoted, bare = match.groups()
        if field_name:
            value = field_quoted if field_quoted is not None else (field_bare or "")
        else:
            value = quoted if quoted is not None else (bare or "")

        canonical = FIELD_ALIASES.get((field_name or "").casefold())
        if field_name and canonical is None:
            # "algo:raro" no es un filtro conocido: se busca como texto literal.
            value = f"{field_name}:{value}"
            predicate = _plain_predicate(value)
        elif canonical:
            predicate = _field_predicate(canonical, value)
        else:
            predicate = _plain_predicate(value)

        if predicate is None:
            continue
        if negate:
            predicates.append(lambda game, p=predicate: not p(game))
        else:
            predicates.append(predicate)
    return SearchQuery(text=text or "", predicates=predicates)
