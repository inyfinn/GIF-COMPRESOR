#!/usr/bin/env python3
"""
compress_quality.py — Kompresja JAKOŚCI GIF (klatki stałe, tylko lossy/kolory)

Poziom 10 = najwyższa jakość (duży plik)
Poziom 1  = najniższa jakość (mały plik)

Wszystkie poziomy używają tej samej liczby klatek (2 z każdych 3).
Timing animacji zachowany jak w oryginale.
Oryginały NIGDY nie są modyfikowane.

Użycie:
  python compress_quality.py --input FOLDER_LUB_PLIK --level 6 [--output FOLDER]
  python compress_quality.py --input "D:/..." --level 7 --output "D:/...Skompresowane"
"""
from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

GIFSICLE_URL = "https://eternallybored.org/misc/gifsicle/releases/gifsicle-1.94-win64.zip"
GIFSICLE_SEARCH = [
    Path(__file__).parent / "_tools" / "gifsicle-1.94" / "gifsicle.exe",
    Path(os.environ.get("TEMP", tempfile.gettempdir())) / "gifsicle" / "gifsicle-1.94" / "gifsicle.exe",
]

# Poziomy 1-10: STAŁA liczba klatek (2z3), RÓŻNA jakość
# Wyniki kalibracji na 300x250 outdoor (77fr oryginał -> 51fr output):
#   10 -> ~911 KB  9 -> ~904 KB  8 -> ~855 KB  7 -> ~808 KB  6 -> ~768 KB
#   5  -> ~737 KB  4 -> ~665 KB  3 -> ~592 KB  2 -> ~517 KB  1 -> ~461 KB
@dataclass(frozen=True)
class QualityPreset:
    level: int
    name: str
    colors: int
    lossy: int

QUALITY_PRESETS = {
    10: QualityPreset(10, "max - bez kompresji obrazu",  256, 0),
    9:  QualityPreset(9,  "bardzo wysoka",               256, 20),
    8:  QualityPreset(8,  "wysoka",                       256, 40),
    7:  QualityPreset(7,  "dobra plus",                   256, 60),
    6:  QualityPreset(6,  "dobra (zalecana)",             256, 80),
    5:  QualityPreset(5,  "srednia wysoka",               192, 80),
    4:  QualityPreset(4,  "srednia",                      128, 90),
    3:  QualityPreset(3,  "srednia niska",                96,  110),
    2:  QualityPreset(2,  "niska",                        64,  140),
    1:  QualityPreset(1,  "min - max kompresja",          48,  200),
}


def find_gifsicle() -> Path:
    for p in GIFSICLE_SEARCH:
        if p.is_file():
            return p
    dst = GIFSICLE_SEARCH[0].parent.parent
    dst.mkdir(parents=True, exist_ok=True)
    zip_path = dst / "gifsicle.zip"
    print("Pobieram gifsicle...")
    urllib.request.urlretrieve(GIFSICLE_URL, zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dst)
    for p in GIFSICLE_SEARCH:
        if p.is_file():
            return p
    raise RuntimeError("Nie udało się zainstalować gifsicle")


def run(gifsicle: Path, args: list[str]) -> None:
    r = subprocess.run([str(gifsicle)] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())


def indices_2of3(n: int) -> list[int]:
    out, i = [], 0
    while i < n:
        out.append(i)
        if i + 1 < n:
            out.append(i + 1)
        i += 3
    return out


def compute_delays(durs: list[int], indices: list[int]) -> list[int]:
    n = len(durs)
    return [sum(durs[idx:(indices[k + 1] if k + 1 < len(indices) else n)])
            for k, idx in enumerate(indices)]


def read_gif_info(path: Path) -> tuple[int, list[int], tuple[int, int]]:
    with Image.open(path) as img:
        w, h = img.size
        n = img.n_frames
        durs = []
        for i in range(n):
            img.seek(i)
            durs.append(img.info.get("duration", 80))
    return n, durs, (w, h)


def compress_one(gifsicle: Path, src: Path, dst: Path, preset: QualityPreset) -> dict:
    n, durs, (w, h) = read_gif_info(src)
    indices = indices_2of3(n)
    delays = compute_delays(durs, indices)
    src_kb = src.stat().st_size / 1024

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        unopt  = tmp / "unopt.gif"
        stepped = tmp / "stepped.gif"
        timed  = tmp / "timed.gif"

        run(gifsicle, ["--unoptimize", str(src), "-o", str(unopt)])
        run(gifsicle, [str(unopt)] + [f"#{i}" for i in indices] + ["-o", str(stepped)])

        frames = []
        with Image.open(stepped) as img:
            for i in range(img.n_frames):
                img.seek(i)
                frames.append(img.copy())
        frames[0].save(timed, save_all=True, append_images=frames[1:],
                       duration=delays, loop=0, optimize=False)

        opt = ["-O3", "--no-dither", "--loopcount=0"]
        if preset.colors < 256:
            opt += ["--colors", str(preset.colors), "--color-method", "blend-diversity"]
        if preset.lossy > 0:
            opt.append(f"--lossy={preset.lossy}")
        run(gifsicle, opt + [str(timed), "-o", str(dst)])

    dst_kb = dst.stat().st_size / 1024
    return {
        "src": src.name, "dims": f"{w}x{h}",
        "src_kb": round(src_kb), "dst_kb": round(dst_kb),
        "src_frames": n, "out_frames": len(indices),
        "level": preset.level, "name": preset.name,
        "reduction": round((1 - dst_kb / src_kb) * 100),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Kompresja jakości GIF — poziom 1 (mały plik) do 10 (wysoka jakość)")
    parser.add_argument("--input", "-i", required=True,
                        help="Folder lub plik GIF do kompresji")
    parser.add_argument("--level", "-l", type=int, default=6, choices=range(1, 11),
                        metavar="1-10",
                        help="Poziom jakości: 1=min, 10=max (domyślnie: 6)")
    parser.add_argument("--output", "-o", default=None,
                        help="Folder wyjściowy (domyślnie: Skompresowane/ w folderze źródłowym)")
    args = parser.parse_args()

    preset = QUALITY_PRESETS[args.level]
    gifsicle = find_gifsicle()

    src_path = Path(args.input)
    if src_path.is_file():
        files = [src_path]
        out_dir = Path(args.output) if args.output else src_path.parent / "Skompresowane"
    else:
        files = sorted(src_path.glob("*.gif"))
        out_dir = Path(args.output) if args.output else src_path / "Skompresowane"

    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"\nKompresja jakości — poziom {args.level}: {preset.name}")
    print(f"Kolory: {preset.colors}, lossy: {preset.lossy}, klatki: 2 z 3 (stałe)")
    print(f"Wyjście: {out_dir}\n")
    print(f"{'Plik':<45} {'Przed':>8} {'Po':>8} {'Klatki':>10}  Redukcja")
    print("-" * 80)

    total_before = total_after = 0
    for src in files:
        if src.parent == out_dir:
            continue
        dst = out_dir / src.name
        print(f"  {src.name:<43}", end=" ", flush=True)
        try:
            r = compress_one(gifsicle, src, dst, preset)
            print(f"{r['src_kb']:>7} KB {r['dst_kb']:>7} KB"
                  f"  {r['src_frames']:>3}->{r['out_frames']:<3}   -{r['reduction']}%")
            total_before += r["src_kb"]
            total_after  += r["dst_kb"]
        except Exception as e:
            print(f"BŁĄD: {e}")

    if files:
        print("-" * 80)
        print(f"RAZEM: {total_before} KB -> {total_after} KB  "
              f"(-{round((1-total_after/total_before)*100) if total_before else 0}%)")
    print(f"\nGotowe. Wyniki w: {out_dir}")


if __name__ == "__main__":
    main()
