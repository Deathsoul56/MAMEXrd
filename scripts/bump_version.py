#!/usr/bin/env python3
"""Sube la versión de MAMEXrd en un solo paso.

    python scripts/bump_version.py 0.4

Actualiza utils/version.py (fuente única: título de ventana, About, nombre del
zip y metadatos del .exe) y añade el esqueleto de la sección en CHANGES.md
para que se complete antes de empaquetar con scripts/package_release.py.
"""

import re
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE = REPO_ROOT / "utils" / "version.py"
CHANGES_FILE = REPO_ROOT / "CHANGES.md"


def main() -> None:
    if len(sys.argv) != 2 or not re.fullmatch(r"v?\d+(\.\d+){1,3}", sys.argv[1]):
        raise SystemExit("Usage: python scripts/bump_version.py <version>   (e.g. 0.4 or 0.4.1)")
    version = sys.argv[1].lstrip("v")

    text = VERSION_FILE.read_text(encoding="utf-8")
    new_text, count = re.subn(r'(MAMEXRD_VERSION\s*=\s*)"[^"]*"', rf'\1"v{version}"', text)
    if count != 1:
        raise SystemExit(f"Could not find MAMEXRD_VERSION in {VERSION_FILE}")
    VERSION_FILE.write_text(new_text, encoding="utf-8")

    changes = CHANGES_FILE.read_text(encoding="utf-8")
    if re.search(rf"^##\s+v{re.escape(version)}\b", changes, re.MULTILINE):
        print(f"CHANGES.md already has a v{version} section; left untouched.")
    else:
        header = f"## v{version} ({date.today().isoformat()})\n\n- TODO: describe the changes.\n\n"
        marker = "# Changelog\n\n"
        if marker not in changes:
            raise SystemExit("CHANGES.md does not start with '# Changelog'.")
        CHANGES_FILE.write_text(changes.replace(marker, marker + header, 1), encoding="utf-8")
        print(f"Added a v{version} skeleton to CHANGES.md (edit the TODO).")

    print(f"Version set to v{version}. Next: python scripts/package_release.py --build")


if __name__ == "__main__":
    main()
