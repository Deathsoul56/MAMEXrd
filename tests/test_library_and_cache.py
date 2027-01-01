import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import library
from utils.lru_cache import LRUCache


def game(rom, **fields):
    return {"rom_name": rom, "title": rom.title(), "has_rom": 0, "is_clone": 0, "is_favorite": 0,
            "driver_status": "good", "play_count": 0, **fields}


class LRUCacheTests(unittest.TestCase):
    def test_evicts_least_recently_used_by_items(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.get("a"), 1)  # "a" pasa a ser el más reciente
        cache.put("c", 3)
        self.assertIn("a", cache)
        self.assertNotIn("b", cache)
        self.assertEqual(len(cache), 2)

    def test_none_values_are_remembered(self):
        cache = LRUCache(2)
        cache["missing"] = None
        self.assertIn("missing", cache)
        self.assertIsNone(cache["missing"])
        self.assertEqual(cache.get("other", "default"), "default")
        with self.assertRaises(KeyError):
            cache["other"]

    def test_byte_limit_evicts_and_rejects_oversized_values(self):
        cache = LRUCache(10, max_bytes=100, sizeof=lambda value: len(value) if value else 0)
        self.assertTrue(cache.put("a", "x" * 60))
        self.assertTrue(cache.put("b", "y" * 60))
        self.assertNotIn("a", cache)
        self.assertEqual(cache.total_bytes, 60)
        self.assertFalse(cache.put("huge", "z" * 101))
        self.assertNotIn("huge", cache)
        self.assertEqual(cache.total_bytes, 60)

    def test_replacing_a_key_adjusts_bytes(self):
        cache = LRUCache(10, max_bytes=100, sizeof=lambda value: len(value))
        cache.put("a", "x" * 50)
        cache.put("a", "x" * 20)
        self.assertEqual(cache.total_bytes, 20)
        self.assertEqual(len(cache), 1)
        cache.clear()
        self.assertEqual((len(cache), cache.total_bytes), (0, 0))


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.games = [
            game("pacman", has_rom=1, manufacturer="Namco", year="1980", is_favorite=1, play_count=3,
                 last_played="2026-01-02", title="Pac-Man (Japan)"),
            game("pacmanc", is_clone=1, rom_via_parent=1, manufacturer="Midway", year="1981"),
            game("galaga", has_rom=1, driver_status="preliminary", verify_status="bad", play_count=1,
                 last_played="2026-03-01"),
            game("ghost"),
        ]

    def roms(self, kind, value, **kwargs):
        return [g["rom_name"] for g in library.category_games(self.games, kind, value, **kwargs)]

    def test_availability_categories(self):
        self.assertEqual(self.roms("available", "1"), ["pacman", "galaga"])
        self.assertEqual(self.roms("available", "playable"), ["pacman", "pacmanc", "galaga"])
        self.assertEqual(self.roms("available", "0"), ["ghost"])

    def test_attribute_categories(self):
        self.assertEqual(self.roms("all", ""), ["pacman", "pacmanc", "galaga", "ghost"])
        self.assertEqual(self.roms("favorite", "1"), ["pacman"])
        self.assertEqual(self.roms("manufacturer", "nam"), ["pacman"])
        self.assertEqual(self.roms("year", "1981"), ["pacmanc"])
        self.assertEqual(self.roms("status", "preliminary"), ["galaga"])
        self.assertEqual(self.roms("clone", "1"), ["pacmanc"])
        self.assertEqual(self.roms("verify", "bad"), ["galaga"])
        self.assertEqual(self.roms("region", "japan"), ["pacman"])
        self.assertEqual(self.roms("unknown", "x"), ["pacman", "pacmanc", "galaga", "ghost"])

    def test_usage_categories(self):
        self.assertEqual(self.roms("usage", "recent"), ["galaga", "pacman"])
        self.assertEqual(self.roms("usage", "never_played"), ["pacmanc"])
        self.assertEqual(self.roms("usage", "nothing"), [])

    def test_recent_is_limited(self):
        many = [game(f"g{i}", play_count=1, last_played=f"2026-01-{i:02d}") for i in range(1, 29)]
        self.assertEqual(len(library.usage_games(many, "recent")), library.RECENT_LIMIT)

    def test_custom_folder_uses_the_resolver(self):
        self.assertEqual(self.roms("custom_folder", "mine", folder_roms=lambda name: ["galaga", "ghost"]),
                         ["galaga", "ghost"])
        self.assertEqual(self.roms("custom_folder", "mine"), [])

    def test_labels(self):
        self.assertEqual(library.category_label("manufacturer", "Capcom"), "Capcom")
        self.assertEqual(library.category_label("region", "usa"), "USA")
        self.assertEqual(library.category_label("verify", "bestavailable"), "Verified: Best Available")
        self.assertEqual(library.category_label("available", "playable"), "Available (With Clones)")
        self.assertEqual(library.category_label("other", ""), "other")

    def test_every_fixed_category_has_a_label_and_unique_key(self):
        groups = (library.MAIN_CATEGORIES, library.STATUS_CATEGORIES, library.USAGE_CATEGORIES,
                  library.VERIFY_CATEGORIES)
        keys = [(c.type, c.value) for group in groups for c in group]
        self.assertEqual(len(keys), len(set(keys)))
        for group in groups:
            for c in group:
                self.assertEqual(library.category_label(c.type, c.value), c.label)


if __name__ == "__main__":
    unittest.main()
