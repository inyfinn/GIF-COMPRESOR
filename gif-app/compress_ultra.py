#!/usr/bin/env python3
"""
ULTRA: max 4 klatki (najdluzej zamrozone + ostatnia), lossy=70.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from compress_quality import find_gifsicle
from gif_core import (
    FREEZE_MS,
    ULTRA_LOSSY,
    encode_gif,
    detect_freeze_indices,
    freeze_blocks,
    read_gif_info,
    ultra_plan,
)


def compress_ultra_one(
    gifsicle: Path,
    src: Path,
    dst: Path,
    max_frames: int = 4,
    lossy: int = ULTRA_LOSSY,
) -> dict:
    n, durs, (w, h) = read_gif_info(src)
    indices, delays = ultra_plan(n, durs, max_frames=max_frames)
    freezes = detect_freeze_indices(durs)
    blocks = freeze_blocks(durs)

    encode_gif(
        gifsicle, src, dst, indices, durs,
        delays=delays, colors=256, lossy=lossy, optimize_only=False,
    )

    src_kb = src.stat().st_size / 1024
    dst_kb = dst.stat().st_size / 1024
    return {
        "src": src.name,
        "dims": f"{w}x{h}",
        "src_kb": round(src_kb),
        "dst_kb": round(dst_kb),
        "src_frames": n,
        "out_frames": len(indices),
        "indices": indices,
        "delays_ms": delays,
        "total_ms": sum(durs),
        "last_frame": n - 1,
        "freeze_blocks": blocks,
        "freeze_frames": freezes,
        "lossy": lossy,
        "freeze_ms_threshold": FREEZE_MS,
        "reduction": round((1 - dst_kb / src_kb) * 100),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="ULTRA: max 4 klatki, lossy=70")
    p.add_argument("--input", "-i", required=True)
    p.add_argument("--output", "-o", default=None)
    p.add_argument("--max-frames", type=int, default=4)
    p.add_argument("--lossy", type=int, default=ULTRA_LOSSY)
    p.add_argument("--report", default=None, help="Zapisz JSON z analiza klatek")
    p.add_argument("--clean", action="store_true")
    args = p.parse_args()

    g = find_gifsicle()
    src_path = Path(args.input)
    if src_path.is_file():
        files, out_dir = [src_path], Path(args.output or src_path.parent / "Skompresowane ULTRA")
    else:
        skip = {"skompresowane", "skompresowane ultra"}
        files = [f for f in sorted(src_path.glob("*.gif")) if f.parent.name.lower() not in skip]
        out_dir = Path(args.output or src_path / "Skompresowane ULTRA")

    out_dir.mkdir(parents=True, exist_ok=True)
    if args.clean:
        for f in out_dir.glob("*.gif"):
            f.unlink()

    reports = []
    print(f"\nULTRA -> {out_dir} (max {args.max_frames} klatek, lossy={args.lossy})\n")
    print(f"{'Plik':<45} {'Przed':>7} {'Po':>7} {'Klatki':>12}  idx")
    print("-" * 90)

    for src in files:
        dst = out_dir / src.name
        try:
            r = compress_ultra_one(g, src, dst, max_frames=args.max_frames, lossy=args.lossy)
            reports.append(r)
            idxs = ",".join(str(i) for i in r["indices"])
            print(
                f"  {r['src']:<43} {r['src_kb']:>6} {r['dst_kb']:>6} "
                f"{r['src_frames']:>3}->{r['out_frames']:<3}   [{idxs}]"
            )
        except Exception as e:
            print(f"  {src.name:<43} BLAD: {e}")

    if args.report:
        Path(args.report).write_text(json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\nGotowe: {out_dir}")


if __name__ == "__main__":
    main()
