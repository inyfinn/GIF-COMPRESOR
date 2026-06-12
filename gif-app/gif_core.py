"""Wspolne funkcje kompresji GIF."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image

REF_W, REF_H = 750, 300
MAX_KB_REF = 599
MIN_FRAMES = 45
FREEZE_MS = 750
ULTRA_LOSSY = 70


def max_kb_for_dims(w: int, h: int) -> int:
    return max(int(MAX_KB_REF * (w * h) / (REF_W * REF_H)), 50)


def run_gifsicle(gifsicle: Path, args: list[str]) -> None:
    r = subprocess.run([str(gifsicle)] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())


def read_gif_info(path: Path) -> tuple[int, list[int], tuple[int, int]]:
    with Image.open(path) as img:
        w, h = img.size
        n = img.n_frames
        durs = []
        for i in range(n):
            img.seek(i)
            durs.append(int(img.info.get("duration", 80) or 80))
    return n, durs, (w, h)


def indices_2of3(n: int) -> list[int]:
    out, i = [], 0
    while i < n:
        out.append(i)
        if i + 1 < n:
            out.append(i + 1)
        i += 3
    return out


def pick_indices(n: int, keep_pct: float) -> list[int]:
    target = max(2, round(n * keep_pct))
    if target >= n:
        return list(range(n))
    step = n / target
    return sorted(set(
        [0] + [round(i * step) for i in range(1, target - 1)] + [n - 1]
    ))


def compute_delays(durs: list[int], indices: list[int]) -> list[int]:
    n = len(durs)
    return [
        sum(durs[idx:(indices[k + 1] if k + 1 < len(indices) else n)])
        for k, idx in enumerate(indices)
    ]


def encode_gif(
    gifsicle: Path,
    src: Path,
    dst: Path,
    indices: list[int],
    durs: list[int],
    *,
    delays: list[int] | None = None,
    colors: int = 256,
    lossy: int = 0,
    optimize_only: bool = False,
) -> None:
    delays = delays if delays is not None else compute_delays(durs, indices)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        unopt = tmp / "unopt.gif"
        stepped = tmp / "stepped.gif"
        timed = tmp / "timed.gif"

        run_gifsicle(gifsicle, ["--unoptimize", str(src), "-o", str(unopt)])
        run_gifsicle(gifsicle, [str(unopt)] + [f"#{i}" for i in indices] + ["-o", str(stepped)])

        frames = []
        with Image.open(stepped) as img:
            for i in range(img.n_frames):
                img.seek(i)
                frames.append(img.copy())
        frames[0].save(
            timed, save_all=True, append_images=frames[1:],
            duration=delays, loop=0, optimize=False,
        )

        opt = ["-O3", "--no-dither", "--loopcount=0"]
        if not optimize_only:
            if colors < 256:
                opt += ["--colors", str(colors), "--color-method", "blend-diversity"]
            if lossy > 0:
                opt.append(f"--lossy={lossy}")
        run_gifsicle(gifsicle, opt + [str(timed), "-o", str(dst)])


def freeze_threshold(durs: list[int], threshold_ms: int = FREEZE_MS) -> int:
    med = sorted(durs)[len(durs) // 2]
    return max(threshold_ms, med * 4, 400)


def detect_freeze_indices(durs: list[int], threshold_ms: int = FREEZE_MS) -> list[int]:
    thr = freeze_threshold(durs, threshold_ms)
    return [i for i, d in enumerate(durs) if d >= thr]


def first_freeze_block(durs: list[int]) -> tuple[int, int]:
    """Pierwsza zamrożona klatka w srodku animacji + koniec bloku freeze."""
    n = len(durs)
    thr = freeze_threshold(durs)
    mid_lo, mid_hi = int(n * 0.08), int(n * 0.92)
    freezes = [i for i in detect_freeze_indices(durs) if mid_lo <= i <= mid_hi]
    first = freezes[0] if freezes else n // 2
    end = first
    while end + 1 < n and durs[end + 1] >= thr:
        end += 1
    return first, end


def pick_mid_frame(start: int, end: int) -> int | None:
    if end - start <= 1:
        return None
    return start + max(1, (end - start) // 2)


def freeze_blocks_chrono(durs: list[int]) -> list[tuple[int, int, int]]:
    """Bloki zamrozonych klatek chronologicznie: (start, end, suma_ms)."""
    n = len(durs)
    thr = freeze_threshold(durs)
    blocks: list[tuple[int, int, int]] = []
    i = 0
    while i < n:
        if durs[i] >= thr:
            start = i
            total = 0
            while i < n and durs[i] >= thr:
                total += durs[i]
                i += 1
            blocks.append((start, i - 1, total))
        else:
            i += 1
    return blocks


def freeze_blocks(durs: list[int]) -> list[tuple[int, int, int]]:
    return sorted(freeze_blocks_chrono(durs), key=lambda b: -b[2])


def ultra_plan(n: int, durs: list[int], max_frames: int = 4) -> tuple[list[int], list[int]]:
    """
    ULTRA: max 4 klatki = najdluzej zamrozone + ostatnia (n-1).
    Pierwsza klatka: czas od startu do konca pierwszego freeze (~2-3 s).
    Ostatnia: reszta animacji (najdluzej).
    """
    if n <= max_frames:
        return list(range(n)), durs[:]

    total = sum(durs)
    last = n - 1
    blocks_chrono = freeze_blocks_chrono(durs)
    blocks_by_len = sorted(blocks_chrono, key=lambda b: -b[2])
    block_at = {b[0]: b for b in blocks_chrono}

    first_freeze_start = blocks_chrono[0][0] if blocks_chrono else n // 2
    first_freeze_end = blocks_chrono[0][1] if blocks_chrono else first_freeze_start
    pre_and_first_freeze = sum(durs[0:first_freeze_end + 1])

    chosen: set[int] = {last}
    for start, _end, _dur in blocks_by_len:
        if len(chosen) >= max_frames:
            break
        if start != last:
            chosen.add(start)

    indices = sorted(chosen)

    delays: list[int] = []
    for k, idx in enumerate(indices):
        if idx == last:
            delays.append(max(total - sum(delays), durs[last]))
        elif k == 0:
            # Pierwsza klatka ULTRA = intro + pierwszy freeze (jak w oryginale)
            delays.append(pre_and_first_freeze)
        elif idx in block_at:
            delays.append(block_at[idx][2])
        else:
            delays.append(durs[idx])

    diff = total - sum(delays)
    if diff:
        delays[-1] += diff

    return indices, delays
