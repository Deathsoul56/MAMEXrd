#!/usr/bin/env python3
"""Package a self-contained, single-file MAMEXrd.exe into a release zip.

Usage (from repo root):
    python scripts/package_release.py --build      # compile + package
    python scripts/package_release.py              # package an existing build

The version comes from utils/version.py (single source of truth); change it
with `python scripts/bump_version.py 0.4`. The packager refuses to run if
CHANGES.md has no section for that version.

Nuitka --onefile embeds Python, Qt and every required DLL in MAMEXrd.exe.
The executable can be placed next to mame.exe without any runtime files
beside it. On startup, Nuitka extracts those embedded files temporarily.
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

BUILD_CMD = (
    "python -m nuitka --standalone --onefile --enable-plugin=pyqt6 "
    "--windows-console-mode=disable --windows-icon-from-ico=resources\\MAMEX.ico "
    "--output-dir=build --output-filename=MAMEXrd.exe --assume-yes-for-downloads main.py"
)


def detect_version() -> str:
    version_file = REPO_ROOT / "utils" / "version.py"
    text = version_file.read_text(encoding="utf-8")
    match = re.search(r'MAMEXRD_VERSION\s*=\s*"v?([^"]+)"', text)
    if not match:
        raise SystemExit(f"Could not find MAMEXRD_VERSION in {version_file}")
    return match.group(1)


def version_numbers(version: str) -> str:
    """Convierte '0.3' o '0.3.1' al formato numérico a.b.c.d que exige Windows."""
    parts = [int(p) for p in re.findall(r"\d+", version)][:4]
    return ".".join(str(p) for p in parts + [0] * (4 - len(parts)))


def build_command(version: str) -> list[str]:
    numbers = version_numbers(version)
    return [
        sys.executable, "-m", "nuitka", "--standalone", "--onefile", "--enable-plugin=pyqt6",
        "--windows-console-mode=disable", "--windows-icon-from-ico=resources\\MAMEX.ico",
        "--output-dir=build", "--output-filename=MAMEXrd.exe", "--assume-yes-for-downloads",
        "--product-name=MAMEXrd", f"--product-version={numbers}", f"--file-version={numbers}",
        "--file-description=MAMEXrd - MAME frontend", "main.py",
    ]


def check_changelog(version: str) -> None:
    changes = (REPO_ROOT / "CHANGES.md").read_text(encoding="utf-8")
    if not re.search(rf"^##\s+v{re.escape(version)}\b", changes, re.MULTILINE):
        raise SystemExit(
            f"CHANGES.md has no section '## v{version}'. Write the changelog first "
            "(scripts/bump_version.py creates the skeleton)."
        )


def release_notes(version: str) -> str:
    """Devuelve el texto de la sección `## vX.Y` de CHANGES.md (sin el encabezado)."""
    changes = (REPO_ROOT / "CHANGES.md").read_text(encoding="utf-8")
    match = re.search(
        rf"^##\s+v{re.escape(version)}\b[^\n]*\n(.*?)(?=^##\s|\Z)", changes, re.MULTILINE | re.DOTALL
    )
    if not match:
        raise SystemExit(f"CHANGES.md has no section '## v{version}'.")
    return match.group(1).strip() + "\n"


def check_tag(tag: str, version: str) -> None:
    if tag.lstrip("vV") != version:
        raise SystemExit(
            f"Tag '{tag}' does not match the app version v{version} (utils/version.py). "
            "Run scripts/bump_version.py and commit before tagging."
        )


def find_exe(build_dir: Path) -> Path:
    candidate = build_dir / "MAMEXrd.exe"
    if candidate.is_file():
        return candidate
    raise SystemExit(
        f"Could not find the onefile executable at {candidate}. Build it first with:\n"
        f"  {BUILD_CMD}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=None, help="Release version (default: read from utils/version.py)")
    parser.add_argument("--build-dir", default="build", help="Nuitka output directory (default: build)")
    parser.add_argument("--arch", default="win64", help="Archive name suffix (default: win64)")
    parser.add_argument("--build", action="store_true", help="Compile the .exe with Nuitka before packaging")
    parser.add_argument("--build-only", action="store_true", help="Compile the .exe and stop (used by CI)")
    parser.add_argument("--check-tag", default=None, metavar="TAG", help="Fail if TAG does not match the app version")
    parser.add_argument("--notes", default=None, metavar="FILE", help="Write this version's CHANGES.md section to FILE")
    args = parser.parse_args()

    version = args.version or detect_version()
    if args.check_tag:
        check_tag(args.check_tag, version)
    check_changelog(version)
    if args.notes:
        Path(args.notes).write_text(release_notes(version), encoding="utf-8")
        print(f"Release notes written to {args.notes}")
        return
    if args.build or args.build_only:
        subprocess.run(build_command(version), cwd=REPO_ROOT, check=True)
    if args.build_only:
        return
    build_dir = (REPO_ROOT / args.build_dir).resolve()
    exe_path = find_exe(build_dir)

    staging_name = f"MAMEXrd-v{version}-{args.arch}"
    staging_dir = REPO_ROOT / staging_name
    if staging_dir.exists():
        try:
            shutil.rmtree(staging_dir)
        except PermissionError as exc:
            raise SystemExit(
                f"Could not remove {staging_dir} ({exc}).\n"
                "Close MAMEXrd.exe and any Explorer/zip window with that "
                "folder open, then try again."
            ) from exc
    staging_dir.mkdir(parents=True)

    # El build onefile ya contiene Python, Qt y todas las dependencias.
    shutil.copy2(exe_path, staging_dir / exe_path.name)
    shutil.copy2(REPO_ROOT / "LICENSE", staging_dir / "LICENSE")
    shutil.copy2(REPO_ROOT / "CHANGES.md", staging_dir / "CHANGES.md")

    archive_path = shutil.make_archive(str(staging_dir), "zip", root_dir=REPO_ROOT, base_dir=staging_name)

    print(f"Packaged: {archive_path}")


if __name__ == "__main__":
    main()
