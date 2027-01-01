import re
from functools import lru_cache
from typing import Dict, FrozenSet, Optional, Set, Tuple


# Orden pensado para las etiquetas más habituales de MAME. Las regiones se
# detectan por segmentos entre paréntesis, nunca por subcadenas del título.
REGION_DEFINITIONS: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("world", "World", ("world",)),
    ("usa", "USA", ("usa", "u.s.a.", "us")),
    ("europe", "Europe", ("europe", "euro", "eu")),
    ("japan", "Japan", ("japan", "jpn", "jp")),
    ("china", "China", ("china", "chn")),
    ("korea", "Korea", ("korea", "kor")),
    ("asia", "Asia", ("asia",)),
    ("brazil", "Brazil", ("brazil", "brasil")),
    ("australia", "Australia", ("australia",)),
    ("germany", "Germany", ("germany", "deutschland")),
    ("spain", "Spain", ("spain", "espana", "españa")),
    ("italy", "Italy", ("italy", "italia")),
    ("france", "France", ("france",)),
    ("uk", "United Kingdom", ("uk", "united kingdom", "great britain", "england")),
    ("russia", "Russia", ("russia", "ussr")),
    ("mexico", "Mexico", ("mexico",)),
    ("canada", "Canada", ("canada",)),
    ("taiwan", "Taiwan", ("taiwan",)),
    ("hong_kong", "Hong Kong", ("hong kong",)),
    ("other", "Other / Unknown", ()),
)

REGION_LABELS = {code: label for code, label, _ in REGION_DEFINITIONS}
_PARENTHESES_RE = re.compile(r"\(([^()]*)\)")


# alias -> (posición de la región en REGION_DEFINITIONS, código). Si un alias se repite gana la
# primera definición, igual que al recorrerlas en orden.
_ALIAS_INDEX: Dict[str, Tuple[int, str]] = {}
for _position, (_code, _label, _aliases) in enumerate(REGION_DEFINITIONS):
    for _alias in _aliases:
        _ALIAS_INDEX.setdefault(_alias, (_position, _code))

_SEGMENT_SPLIT = re.compile(r"[,/+]").split
_OTHER: FrozenSet[str] = frozenset({"other"})


def _segment_region(value: str) -> Optional[str]:
    """Región de un segmento ya normalizado: alias exacto o alias seguido de un espacio."""
    best = _ALIAS_INDEX.get(value)
    space = value.find(" ")
    while space != -1:
        hit = _ALIAS_INDEX.get(value[:space])
        if hit is not None and (best is None or hit[0] < best[0]):
            best = hit
        space = value.find(" ", space + 1)
    return best[1] if best else None


@lru_cache(maxsize=131072)
def _regions_for_title(title: str) -> FrozenSet[str]:
    if "(" not in title:
        return _OTHER
    regions = set()
    for match in _PARENTHESES_RE.finditer(title):
        for segment in _SEGMENT_SPLIT(match.group(1)):
            value = segment.strip().casefold()
            if value:
                code = _segment_region(value)
                if code:
                    regions.add(code)
    return frozenset(regions) if regions else _OTHER


def get_regions_for_title(title: str) -> FrozenSet[str]:
    """Devuelve los códigos de región presentes en un título de máquina MAME.

    El resultado se memoriza por título: recargar el catálogo completo no vuelve a calcularlo.
    """
    return _regions_for_title(title or "")


def get_region_label(region_code: str) -> str:
    return REGION_LABELS.get(region_code, region_code)


def format_regions(regions: Set[str]) -> str:
    """Etiquetas ordenadas y deterministas para la columna Region."""
    return " / ".join(
        label for code, label, _ in REGION_DEFINITIONS
        if code in regions
    )
