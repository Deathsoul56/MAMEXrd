import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.search_query import parse_query

GAMES = [
    {"rom_name": "sf2", "title": "Street Fighter II (World 910522)", "year": "1991",
     "manufacturer": "Capcom", "driver": "capcom/cps1.cpp", "driver_status": "good",
     "is_clone": 0, "has_rom": 1, "is_favorite": 1, "play_count": 5, "verify_status": "good"},
    {"rom_name": "sf2ce", "title": "Street Fighter II' - Champion Edition (USA)", "year": "1992",
     "manufacturer": "Capcom", "driver": "capcom/cps1.cpp", "driver_status": "good",
     "is_clone": 1, "has_rom": 1, "is_favorite": 0, "play_count": 0, "verify_status": "bad"},
    {"rom_name": "mslug", "title": "Metal Slug - Super Vehicle-001", "year": "1996",
     "manufacturer": "SNK", "driver": "snk/neogeo.cpp", "driver_status": "good",
     "is_clone": 0, "has_rom": 1, "is_favorite": 0, "play_count": 2, "verify_status": "bestavailable"},
    {"rom_name": "kof98", "title": "The King of Fighters '98 (Japan)", "year": "1998",
     "manufacturer": "SNK", "driver": "snk/neogeo.cpp", "driver_status": "imperfect",
     "is_clone": 0, "has_rom": 0, "is_favorite": 0, "play_count": 0},
    {"rom_name": "old", "title": "Some Old Game", "year": "19??",
     "manufacturer": "Unknown", "driver": "x.cpp", "driver_status": "preliminary",
     "is_clone": 0, "has_rom": 0, "is_favorite": 0, "play_count": 0},
]


def roms(text):
    return [g["rom_name"] for g in parse_query(text).filter(GAMES)]


class SearchQueryTests(unittest.TestCase):
    def test_empty_matches_everything(self):
        self.assertTrue(parse_query("").is_empty)
        self.assertTrue(parse_query("   ").is_empty)
        self.assertEqual(len(roms("")), len(GAMES))

    def test_plain_text_matches_title_or_rom(self):
        self.assertEqual(roms("metal"), ["mslug"])
        self.assertEqual(roms("KOF98"), ["kof98"])
        self.assertEqual(roms("street fighter"), ["sf2", "sf2ce"])  # AND de palabras

    def test_quoted_phrase(self):
        self.assertEqual(roms('"street fighter ii\'"'), ["sf2ce"])
        self.assertEqual(roms('"fighter street"'), [])

    def test_year_filters(self):
        self.assertEqual(roms("year:1991"), ["sf2"])
        self.assertEqual(roms("year:1990-1996"), ["sf2", "sf2ce", "mslug"])
        self.assertEqual(roms("year:1996-1990"), ["sf2", "sf2ce", "mslug"])
        self.assertEqual(roms("year:>1995"), ["mslug", "kof98"])
        self.assertEqual(roms("year:>=1996"), ["mslug", "kof98"])
        self.assertEqual(roms("year:<1992"), ["sf2"])
        self.assertEqual(roms("year:<=1992"), ["sf2", "sf2ce"])
        self.assertEqual(roms("year:199?"), ["sf2", "sf2ce", "mslug", "kof98"])
        self.assertEqual(roms("year:19??"), ["sf2", "sf2ce", "mslug", "kof98", "old"])

    def test_text_fields(self):
        self.assertEqual(roms("mfr:snk"), ["mslug", "kof98"])
        self.assertEqual(roms("manufacturer:capcom"), ["sf2", "sf2ce"])
        self.assertEqual(roms("driver:neogeo"), ["mslug", "kof98"])
        self.assertEqual(roms("rom:sf2"), ["sf2", "sf2ce"])
        self.assertEqual(roms("title:champion"), ["sf2ce"])

    def test_region_status_and_flags(self):
        self.assertEqual(roms("region:usa"), ["sf2ce"])
        self.assertEqual(roms("region:world"), ["sf2"])
        self.assertEqual(roms("region:japan"), ["kof98"])
        self.assertEqual(roms("status:working"), ["sf2", "sf2ce", "mslug"])
        self.assertEqual(roms("status:imperfect"), ["kof98"])
        self.assertEqual(roms("clone:yes"), ["sf2ce"])
        self.assertEqual(roms("clone:no"), ["sf2", "mslug", "kof98", "old"])
        self.assertEqual(roms("available:no"), ["kof98", "old"])
        self.assertEqual(roms("fav:yes"), ["sf2"])
        self.assertEqual(roms("played:yes"), ["sf2", "mslug"])
        self.assertEqual(roms("played:no"), ["sf2ce", "kof98", "old"])

    def test_verification(self):
        self.assertEqual(roms("verified:good"), ["sf2"])
        self.assertEqual(roms("verified:bad"), ["sf2ce"])
        self.assertEqual(roms("verified:best"), ["mslug"])

    def test_negation_and_combination(self):
        self.assertEqual(roms("-clone:yes mfr:capcom"), ["sf2"])
        self.assertEqual(roms("-metal"), ["sf2", "sf2ce", "kof98", "old"])
        self.assertEqual(roms("mfr:snk year:>1997 available:no"), ["kof98"])

    def test_incomplete_or_unknown_terms_do_not_empty_the_list(self):
        self.assertEqual(len(roms("year:>")), len(GAMES))
        self.assertEqual(len(roms("clone:maybe")), len(GAMES))
        self.assertEqual(len(roms("mfr:")), len(GAMES))
        self.assertEqual(roms("foo:bar"), [])  # campo desconocido: se busca como texto literal

    def test_field_names_are_case_insensitive(self):
        self.assertEqual(roms("MFR:Capcom"), ["sf2", "sf2ce"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
