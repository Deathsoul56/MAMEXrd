from typing import Any, Mapping


def is_playable(game: Mapping[str, Any]) -> bool:
    """True si el juego puede ejecutarse: tiene archivo propio o usa el zip de su padre."""
    return bool(game.get("has_rom") or game.get("rom_via_parent"))
