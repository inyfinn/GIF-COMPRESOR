"""Rozszerzanie szablonow nazw folderow i plikow (zmienne jak w narzedziach do batch rename)."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image

_COUNTERS: dict[str, int] = {}


def reset_counters() -> None:
    _COUNTERS.clear()


def _file_dt(path: Path) -> datetime:
    ts = path.stat().st_ctime
    return datetime.fromtimestamp(ts)


def _image_size(path: Path) -> tuple[int, int]:
    try:
        with Image.open(path) as img:
            return img.size
    except Exception:
        return 0, 0


def _pad(n: int, width: int) -> str:
    return str(n).zfill(max(width, 1))


def _expand_counter(match: re.Match, key: str) -> str:
    body = match.group(1) or ""
    start = 1
    inc = 1
    pad = 0
    for part in body.split(","):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            k, v = k.strip(), v.strip()
            if k == "start":
                start = int(v)
            elif k == "increment":
                inc = int(v)
            elif k == "padding":
                pad = int(v)
    if key not in _COUNTERS:
        _COUNTERS[key] = start
    val = _COUNTERS[key]
    _COUNTERS[key] = val + inc
    return _pad(val, pad) if pad else str(val)


def _expand_random(match: re.Match) -> str:
    import random
    import string

    spec = match.group(1)
    if spec == "ruuidv4":
        return str(uuid.uuid4())
    m = re.match(r"rstringalnum=(\d+)", spec)
    if m:
        n = int(m.group(1))
        chars = string.ascii_letters + string.digits
        return "".join(random.choice(chars) for _ in range(n))
    m = re.match(r"rstringalpha=(\d+)", spec)
    if m:
        n = int(m.group(1))
        return "".join(random.choice(string.ascii_letters) for _ in range(n))
    m = re.match(r"rstringdigit=(\d+)", spec)
    if m:
        n = int(m.group(1))
        return "".join(random.choice(string.digits) for _ in range(n))
    return match.group(0)


def expand_template(
    template: str,
    *,
    src_file: Path | None = None,
    src_folder: Path | None = None,
    counter_key: str = "default",
) -> str:
    """Zamienia zmienne w szablonie. Pusty szablon -> Skompresowane."""
    if not template or not template.strip():
        return "Skompresowane"

    path = src_file or src_folder
    dt = _file_dt(path) if path and path.exists() else datetime.now()
    w, h = _image_size(src_file) if src_file and src_file.is_file() else (0, 0)

    folder = src_folder or (src_file.parent if src_file else Path("."))
    fname = src_file.name if src_file else ""
    stem = src_file.stem if src_file else ""
    ext = src_file.suffix.lstrip(".") if src_file else "gif"

    repl = {
        "$YYYY": dt.strftime("%Y"),
        "$YY": dt.strftime("%y"),
        "$Y": dt.strftime("%Y")[-1],
        "$MMMM": dt.strftime("%B"),
        "$MMM": dt.strftime("%b"),
        "$MM": dt.strftime("%m"),
        "$M": str(dt.month),
        "$DDDD": dt.strftime("%A"),
        "$DDD": dt.strftime("%a"),
        "$DD": dt.strftime("%d"),
        "$D": str(dt.day),
        "$HH": dt.strftime("%I"),
        "$H": str(int(dt.strftime("%I"))),
        "$TT": dt.strftime("%p"),
        "$tt": dt.strftime("%p").lower(),
        "$hh": dt.strftime("%H"),
        "$h": str(dt.hour),
        "$mm": dt.strftime("%M"),
        "$m": str(dt.minute),
        "$ss": dt.strftime("%S"),
        "$s": str(dt.second),
        "$fff": dt.strftime("%f")[:3],
        "$WIDTH": str(w),
        "$HEIGHT": str(h),
        "$FILENAME": fname,
        "$BASENAME": stem,
        "$EXT": ext,
        "$FOLDER": str(folder),
        "$FOLDERNAME": folder.name,
    }

    out = template
    out = re.sub(
        r"\$\{(ruuidv4|rstringalnum=\d+|rstringalpha=\d+|rstringdigit=\d+)\}",
        _expand_random,
        out,
    )
    out = re.sub(r"\$\{([^}]*)\}", lambda m: _expand_counter(m, counter_key), out)
    for k in sorted(repl.keys(), key=len, reverse=True):
        out = out.replace(k, repl[k])

    # Usun niedozwolone znaki Windows
    out = re.sub(r'[<>:"|?*]', "_", out)
    return out.strip() or "Skompresowane"
