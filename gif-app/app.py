#!/usr/bin/env python3
"""GIF Compressor - Flask server."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import time
import traceback
import uuid
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request, send_file, stream_with_context

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from compress_frames import FRAME_PRESETS, find_gifsicle, reduce_frames_one
from compress_quality import QUALITY_PRESETS, compress_one
from compress_ultra import compress_ultra_one
from name_template import expand_template, reset_counters

SKIP_DIRS = {"skompresowane", "skompresowane ultra"}

app = Flask(__name__)
JOBS: dict[str, dict] = {}
JOB_LOCK = threading.Lock()
PREVIEWS: dict[str, Path] = {}
PREVIEW_LOCK = threading.Lock()


def new_job(job_id: str) -> None:
    with JOB_LOCK:
        JOBS[job_id] = {"messages": [], "done": False, "error": None}


def push_msg(job_id: str, msg: str) -> None:
    with JOB_LOCK:
        JOBS[job_id]["messages"].append(msg)


def finish_job(job_id: str, error: str | None = None) -> None:
    with JOB_LOCK:
        JOBS[job_id]["done"] = True
        JOBS[job_id]["error"] = error


def list_gifs_in_folder(folder: Path) -> list[str]:
    if folder.name.lower() in SKIP_DIRS:
        return []
    out = []
    for f in sorted(folder.glob("*.gif")):
        if f.parent.name.lower() in SKIP_DIRS:
            continue
        out.append(f.name)
    return out


def run_compress(gifsicle, mode: str, level: int, src: Path, dst: Path) -> dict:
    if mode == "quality":
        return compress_one(gifsicle, src, dst, QUALITY_PRESETS[level])
    if mode == "frames":
        return reduce_frames_one(gifsicle, src, dst, FRAME_PRESETS[level])
    if mode == "ultra":
        return compress_ultra_one(gifsicle, src, dst)
    raise ValueError(f"Nieznany tryb: {mode}")


def resolve_output_dir(
    export_mode: str,
    src_folder: Path,
    src_file: Path,
    out_template: str,
    merged_root: Path | None,
) -> Path:
    if export_mode == "merged" and merged_root:
        return merged_root
    name = expand_template(out_template, src_file=src_file, src_folder=src_folder)
    if Path(name).is_absolute():
        return Path(name)
    return src_folder / name


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/pick-folder")
def pick_folder():
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.wm_attributes("-topmost", True)
        folder = filedialog.askdirectory(title="Wybierz folder z plikami GIF")
        root.destroy()
        if not folder:
            return jsonify({"path": "", "files": []})
        folder = folder.replace("/", "\\")
        p = Path(folder)
        return jsonify({"path": str(p), "files": list_gifs_in_folder(p)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/pick-folders")
def pick_folders():
    """Wielokrotny wybor folderow (okno dialogowe w petli)."""
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox

        root = tk.Tk()
        root.withdraw()
        root.wm_attributes("-topmost", True)
        folders: list[str] = []
        while True:
            folder = filedialog.askdirectory(
                title=f"Wybierz folder ({len(folders)} dodanych). Anuluj aby zakonczyc."
            )
            if not folder:
                break
            folder = folder.replace("/", "\\")
            if folder not in folders:
                folders.append(folder)
            if not messagebox.askyesno("GIF Compressor", "Dodac kolejny folder?"):
                break
        root.destroy()
        items = []
        for f in folders:
            p = Path(f)
            items.append({"path": str(p), "files": list_gifs_in_folder(p)})
        return jsonify({"folders": items})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/list-folder", methods=["POST"])
def list_folder():
    data = request.json or {}
    folder = Path(data.get("path", ""))
    if not folder.is_dir():
        return jsonify({"error": "Folder nie istnieje"}), 400
    return jsonify({"path": str(folder), "files": list_gifs_in_folder(folder)})


@app.route("/api/resolve-paths", methods=["POST"])
def resolve_paths():
    """Waliduje sciezki absolutne (drag z Eksploratora / wklejka)."""
    data = request.json or {}
    raw = data.get("paths", [])
    folders = []
    for item in raw:
        p = str(item).strip().strip('"')
        if p.lower().startswith("file:///"):
            p = p[8:].replace("/", "\\")
        p = Path(p)
        if p.is_dir():
            folders.append({"path": str(p), "files": list_gifs_in_folder(p)})
        elif p.is_file() and p.suffix.lower() == ".gif":
            parent = p.parent
            folders.append({"path": str(parent), "files": [p.name]})
    return jsonify({"folders": folders})


@app.route("/api/preview", methods=["POST"])
def preview():
    data = request.json or {}
    mode = data.get("mode", "quality")
    level = int(data.get("level", 6))
    folder = Path(data.get("folder", ""))
    filename = data.get("file", "")
    src = folder / filename

    if not src.is_file():
        return jsonify({"error": "Plik nie istnieje"}), 400

    try:
        gifsicle = find_gifsicle()
        tmp = Path(tempfile.gettempdir()) / f"gifprev_{uuid.uuid4().hex}.gif"
        r = run_compress(gifsicle, mode, level, src, tmp)

        pid = uuid.uuid4().hex
        with PREVIEW_LOCK:
            old = [k for k, v in PREVIEWS.items() if not v.exists()]
            for k in old:
                PREVIEWS.pop(k, None)
            PREVIEWS[pid] = tmp

        return jsonify({
            "preview_id": pid,
            "url": f"/api/preview-file/{pid}",
            "original_url": f"/api/source-file?folder={folder}&file={filename}",
            **r,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/preview-file/<preview_id>")
def preview_file(preview_id: str):
    with PREVIEW_LOCK:
        path = PREVIEWS.get(preview_id)
    if not path or not path.is_file():
        return jsonify({"error": "Podglad wygasl"}), 404
    return send_file(path, mimetype="image/gif")


@app.route("/api/source-file")
def source_file():
    folder = Path(request.args.get("folder", ""))
    filename = request.args.get("file", "")
    src = folder / filename
    if not src.is_file():
        return jsonify({"error": "Brak pliku"}), 404
    return send_file(src, mimetype="image/gif")


@app.route("/api/compress", methods=["POST"])
def compress():
    data = request.json or {}
    mode = data.get("mode", "quality")
    level = int(data.get("level", 6))
    export_mode = data.get("export_mode", "per_folder")
    default_out = "Skompresowane ULTRA" if mode == "ultra" else "Skompresowane"
    out_template = data.get("out_template", default_out)
    merged_base = data.get("merged_base", "").strip()
    folders_data = data.get("folders", [])
    job_id = str(time.time_ns())

    new_job(job_id)

    def run():
        try:
            gifsicle = find_gifsicle()
            reset_counters()

            merged_root: Path | None = None
            if export_mode == "merged":
                if merged_base:
                    sample = Path(merged_base)
                    if sample.is_absolute():
                        merged_root = sample
                    else:
                        first = Path(folders_data[0]["path"]) if folders_data else Path(".")
                        merged_root = first.parent / merged_base
                else:
                    first = Path(folders_data[0]["path"]) if folders_data else Path(".")
                    merged_root = first.parent / expand_template(
                        out_template, src_folder=first
                    )
                merged_root.mkdir(parents=True, exist_ok=True)
                push_msg(job_id, json.dumps({"type": "info", "msg": f"Folder zbiorczy: {merged_root}"}))

            tasks: list[tuple[Path, Path, str]] = []
            for fd in folders_data:
                folder = Path(fd["path"])
                if not folder.is_dir():
                    continue
                sel = fd.get("files") or list_gifs_in_folder(folder)
                for name in sel:
                    src = folder / name
                    if not src.is_file():
                        continue
                    out_dir = resolve_output_dir(
                        export_mode, folder, src, out_template, merged_root
                    )
                    tasks.append((src, out_dir, name))

            push_msg(job_id, json.dumps({"type": "start", "total": len(tasks)}))

            for i, (src, out_dir, name) in enumerate(tasks):
                out_dir.mkdir(parents=True, exist_ok=True)
                dst = out_dir / src.name
                if export_mode == "merged" and len(folders_data) > 1:
                    dst = out_dir / f"{src.parent.name}_{src.name}"

                push_msg(job_id, json.dumps({
                    "type": "progress", "file": name,
                    "index": i + 1, "total": len(tasks),
                }))
                try:
                    r = run_compress(gifsicle, mode, level, src, dst)
                    r["output_dir"] = str(out_dir)
                    push_msg(job_id, json.dumps({"type": "result", **r}))
                except Exception as e:
                    push_msg(job_id, json.dumps({"type": "error", "file": name, "msg": str(e)}))

            out_dirs = sorted({str(t[1]) for t in tasks})
            push_msg(job_id, json.dumps({"type": "done", "output_dirs": out_dirs}))
            finish_job(job_id)
        except Exception as e:
            push_msg(job_id, json.dumps({"type": "fatal", "msg": traceback.format_exc()}))
            finish_job(job_id, str(e))

    threading.Thread(target=run, daemon=True).start()
    return jsonify({"job_id": job_id})


@app.route("/api/job/<job_id>")
def job_stream(job_id: str):
    def generate():
        cursor = 0
        while True:
            with JOB_LOCK:
                job = JOBS.get(job_id)
                if not job:
                    yield f"data: {json.dumps({'type':'fatal','msg':'Unknown job'})}\n\n"
                    return
                msgs = job["messages"][cursor:]
                done = job["done"]
            for msg in msgs:
                yield f"data: {msg}\n\n"
            cursor += len(msgs)
            if done and not msgs:
                return
            if not done:
                time.sleep(0.2)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    print("\n  GIF Compressor uruchomiony")
    print("  http://localhost:5050\n")
    app.run(host="0.0.0.0", port=5050, debug=False)
