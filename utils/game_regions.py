import re
from typing import Set, Tuple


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


def get_regions_for_title(title: str) -> Set[str]:
    """Devuelve códigos de región presentes en un título de máquina MAME."""
    regions: Set[str] = set()
    for match in _PARENTHESES_RE.finditer(title or ""):
        for segment in re.split(r"[,/+]", match.group(1)):
            value = segment.strip().casefold()
            if not value:
                continue
            for code, _, aliases in REGION_DEFINITIONS:
                if any(
                    value == alias or value.startswith(f"{alias} ")
                    for alias in aliases
                ):
                    regions.add(code)
                    break

    if not regions:
        regions.add("other")
    return regions


def get_region_label(region_code: str) -> str:
    return REGION_LABELS.get(region_code, region_code)


def format_regions(regions: Set[str]) -> str:
    """Etiquetas ordenadas y deterministas para la columna Region."""
    return " / ".join(
        label for code, label, _ in REGION_DEFINITIONS
        if code in regions
    )
