#!/usr/bin/env python3
"""
compress_frames.py — Redukcja KLATEK GIF (jakość bez zmian, tylko klatki)

Poziom 10 = 90% klatek oryginału (prawie bez zmian)
Poziom 1  = 10% klatek oryginału (bardzo mało klatek)

Timing animacji ZAWSZE zachowany — każda klatka dostaje czas proporcjonalny
do liczby klatek pominiętych za nią. Pauzy i zamrożenia są zachowane.
Oryginały NIGDY nie są modyfikowane.

Użycie:
  python compress_frames.py --input FOLDER_LUB_PLIK --level 6 [--output FOLDER]
  python compress_frames.py --input "D:/...Skompresowane" --level 7
"""
from __future__ import annotations

import argparse
import math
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

# Poziomy 1-10: jaki % klatek zachować
# 10 = 90%  9 = 80%  8 = 70%  7 = 62%  6 = 55%  5 = 48%  4 = 40%  3 = 33%  2 = 25%  1 = 15%
@dataclass(frozen=True)
class FramePreset:
    level: int
    name: str
    keep_pct: float  # 0.0 - 1.0


FRAME_PRESETS = {
    10: FramePreset(10, "90% klatek — prawie bez zmian",   0.90),
    9:  FramePreset(9,  "80% klatek — minimalna redukcja", 0.80),
    8:  FramePreset(8,  "70% klatek — lekka redukcja",     0.70),
    7:  FramePreset(7,  "62% klatek — umiarkowana",        0.62),
    6:  FramePreset(6,  "55% klatek — 2 z 3 (domyślne)",  0.55),
    5:  FramePreset(5,  "48% klatek — co 2. klatka",       0.48),
    4:  FramePreset(4,  "40% klatek — mocna redukcja",     0.40),
    3:  FramePreset(3,  "33% klatek — co 3. klatka",       0.33),
    2:  FramePreset(2,  "25% klatek — co 4. klatka",       0.25),
    1:  FramePreset(1,  "15% klatek — max redukcja",        0.15),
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


def pick_indices(n: int, keep_pct: float) -> list[int]:
    """Równomiernie rozłóż klatki, zawsze zachowując #0 i ostatnią."""
    target = max(2, round(n * keep_pct))
    if target >= n:
        return list(range(n))
    step = n / target
    indices = sorted(set(
        [0] + [round(i * step) for i in range(1, target - 1)] + [n - 1]
    ))
    return indices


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


def reduce_frames_one(gifsicle: Path, src: Path, dst: Path, preset: FramePreset) -> dict:
    n, durs, (w, h) = read_gif_info(src)
    indices = pick_indices(n, preset.keep_pct)
    delays  = compute_delays(durs, indices)
    src_kb  = src.stat().st_size / 1024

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

        # Tylko re-optymalizacja struktur delta — BEZ zmiany kolorów i jakości
        run(gifsicle, ["-O3", "--loopcount=0", str(timed), "-o", str(dst)])

    dst_kb = dst.stat().st_size / 1024
    return {
        "src": src.name, "dims": f"{w}x{h}",
        "src_kb": round(src_kb), "dst_kb": round(dst_kb),
        "src_frames": n, "out_frames": len(indices),
        "kept_pct": round(len(indices) / n * 100),
        "level": preset.level, "name": preset.name,
        "reduction": round((1 - dst_kb / src_kb) * 100),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Redukcja klatek GIF — poziom 1 (mało klatek) do 10 (prawie bez zmian)")
    parser.add_argument("--input", "-i", required=True,
                        help="Folder lub plik GIF")
    parser.add_argument("--level", "-l", type=int, default=6, choices=range(1, 11),
                        metavar="1-10",
                        help="Poziom redukcji: 1=10%% klatek, 10=90%% klatek (domyślnie: 6)")
    parser.add_argument("--output", "-o", default=None,
                        help="Folder wyjściowy (domyślnie: Skompresowane/ w folderze źródłowym)")
    args = parser.parse_args()

    preset = FRAME_PRESETS[args.level]
    gifsicle = find_gifsicle()

    src_path = Path(args.input)
    if src_path.is_file():
        files = [src_path]
        out_dir = Path(args.output) if args.output else src_path.parent / "Skompresowane"
    else:
        files = sorted(src_path.glob("*.gif"))
        out_dir = Path(args.output) if args.output else src_path / "Skompresowane"

    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"\nRedukcja klatek — poziom {args.level}: {preset.name}")
    print(f"Zachowanych klatek: {round(preset.keep_pct*100)}% oryginału")
    print(f"Wyjście: {out_dir}\n")
    print(f"{'Plik':<45} {'Przed':>8} {'Po':>8} {'Klatki':>12}  Redukcja")
    print("-" * 82)

    total_before = total_after = 0
    for src in files:
        if src.parent == out_dir:
            continue
        dst = out_dir / src.name
        print(f"  {src.name:<43}", end=" ", flush=True)
        try:
            r = reduce_frames_one(gifsicle, src, dst, preset)
            print(f"{r['src_kb']:>7} KB {r['dst_kb']:>7} KB"
                  f"  {r['src_frames']:>3}->{r['out_frames']:<3} ({r['kept_pct']}%)"
                  f"  -{r['reduction']}%")
            total_before += r["src_kb"]
            total_after  += r["dst_kb"]
        except Exception as e:
            print(f"BŁĄD: {e}")

    if files:
        print("-" * 82)
        print(f"RAZEM: {total_before} KB -> {total_after} KB  "
              f"(-{round((1-total_after/total_before)*100) if total_before else 0}%)")
    print(f"\nGotowe. Wyniki w: {out_dir}")


if __name__ == "__main__":
    main()
