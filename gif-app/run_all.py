#!/usr/bin/env python3
"""Kompresja wszystkich kampanii: poziom 6 + ULTRA."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
QUALITY_LEVEL = 6
CAMPAIGNS = [
    Path(r"D:\Marketing\- POLSKA\08 - KAMAPANIE\2026\PRZEKĄSKI\JUSTTAG - outdoor\GIF"),
    Path(r"D:\Marketing\- POLSKA\08 - KAMAPANIE\2026\PRZEKĄSKI\JUSTTAG - sport\GIF"),
    Path(r"D:\Marketing\- POLSKA\08 - KAMAPANIE\2026\PRZEKĄSKI\JUSTTAG - ogólna\GIF"),
]


def clean(folder: Path, name: str) -> None:
    d = folder / name
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*.gif"):
        f.unlink()


def run(script: str, args: list[str], folder: Path) -> None:
    print(f"\n{'='*70}\n{script} {' '.join(args)} -> {folder}\n{'='*70}")
    subprocess.run([sys.executable, "-u", str(ROOT / script)] + args, cwd=str(ROOT), check=False)


def main() -> None:
    for camp in CAMPAIGNS:
        if not camp.is_dir():
            print(f"BRAK: {camp}")
            continue
        clean(camp, "Skompresowane")
        clean(camp, "Skompresowane ULTRA")
        run("compress_quality.py", ["-i", str(camp), "-l", str(QUALITY_LEVEL)], camp)
        run("compress_ultra.py", ["-i", str(camp), "--clean"], camp)
    print("\nWSZYSTKO GOTOWE.")


if __name__ == "__main__":
    main()
