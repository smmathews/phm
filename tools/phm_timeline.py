#!/usr/bin/env python3
"""
phm_timeline.py -- state-labelled contact sheets of the WHOLE film, for human review.

Purpose: let a person find every place where the automatic space/Earth decision is
wrong, by scanning images instead of scrubbing video.  Each thumbnail is labelled
with its timecode and bordered by the decision:

    blue  = space   (rendered from disc 2)
    amber = earth   (rendered from disc 1)

So a misclassification is instantly visible: a room on Earth inside a blue border,
or a starfield inside an amber one.

One decode pass produces every thumbnail (5s interval by default), then a second
pass tiles them with labels.  Writes timeline.csv alongside, so corrections can be
expressed as simple frame ranges.

Usage:
    phm_timeline.py --mkv D:\\PHM\\d1.mkv --edl D:\\PHM\\work\\edl.json \
                    --out D:\\PHM\\work\\timeline --interval 5
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

BLUE = (60, 150, 255)
AMBER = (255, 170, 40)
GREY = (70, 70, 70)


def tc(frame: int, fps: float) -> str:
    s = frame / fps
    return f"{int(s//3600)}:{int((s%3600)//60):02d}:{s%60:05.2f}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mkv", required=True)
    ap.add_argument("--edl", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between thumbnails")
    ap.add_argument("--cols", type=int, default=12)
    ap.add_argument("--rows", type=int, default=10)
    ap.add_argument("--tw", type=int, default=256)
    ap.add_argument("--th", type=int, default=144)
    ap.add_argument("--hwaccel", default="cuda")
    ap.add_argument("--keep-frames", action="store_true")
    args = ap.parse_args()

    edl = json.loads(Path(args.edl).read_text())
    fps = edl["fps"]
    total = edl["frames"]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    frames_dir = out / "_thumbs"
    frames_dir.mkdir(exist_ok=True)
    for f in frames_dir.glob("*.png"):
        f.unlink()

    # ---- one decode pass -> thumbnails -----------------------------------
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y"]
    if args.hwaccel:
        cmd += ["-hwaccel", args.hwaccel]
    cmd += ["-i", args.mkv,
            "-vf", f"fps=1/{args.interval:g},scale={args.tw}:{args.th}:flags=area",
            "-fps_mode", "passthrough",
            str(frames_dir / "t%06d.png")]
    print(f"extracting a thumbnail every {args.interval:g}s ...", flush=True)
    if subprocess.call(cmd) != 0:
        print("ERROR: ffmpeg thumbnail pass failed", file=sys.stderr)
        return 1
    thumbs = sorted(frames_dir.glob("t*.png"))
    print(f"{len(thumbs)} thumbnails", flush=True)

    # ---- decision per frame ----------------------------------------------
    kind = np.array(["?"] * total, dtype="<U1")
    src = np.array(["?"] * total, dtype="<U6")
    for s in edl["segments"]:
        k = "S" if s["kind"] == "space" else "E"
        a, b = s["start_frame"], min(s["end_frame"] + 1, total)
        kind[a:b] = k
        src[a:b] = s["source"]

    # ---- tile into sheets -------------------------------------------------
    per_sheet = args.cols * args.rows
    rows_csv = []
    n_sheets = (len(thumbs) + per_sheet - 1) // per_sheet
    for sh in range(n_sheets):
        chunk = thumbs[sh * per_sheet:(sh + 1) * per_sheet]
        sheet = Image.new("RGB", (args.cols * args.tw, args.rows * (args.th + 13) + 18), (12, 12, 12))
        d = ImageDraw.Draw(sheet)
        t0 = (sh * per_sheet) * args.interval
        d.rectangle([0, 0, sheet.width - 1, 15], fill=(0, 0, 0))
        d.text((5, 2), f"sheet {sh+1}/{n_sheets}   {int(t0//60):3d}:{t0%60:04.1f} onward   "
                       f"blue = space(disc2)   amber = earth(disc1)",
               fill=(200, 255, 200))
        for i, fp in enumerate(chunk):
            idx = sh * per_sheet + i
            frame = int(round(idx * args.interval * fps))
            frame = min(frame, total - 1)
            k = kind[frame]
            col = BLUE if k == "S" else (AMBER if k == "E" else GREY)
            x = (i % args.cols) * args.tw
            y = 18 + (i // args.cols) * (args.th + 13)
            try:
                im = Image.open(fp).convert("RGB")
            except Exception:  # noqa: BLE001
                continue
            sheet.paste(im, (x, y + 12))
            d.rectangle([x, y, x + args.tw - 1, y + args.th + 11], outline=col, width=3)
            d.rectangle([x, y, x + args.tw - 1, y + 11], fill=(0, 0, 0))
            d.text((x + 3, y + 1), f"{tc(frame, fps)}  {k}", fill=col)
            rows_csv.append({"sheet": sh + 1, "cell": i + 1, "frame": frame,
                             "timecode": tc(frame, fps), "state": k, "source": src[frame]})
        sheet.save(out / f"sheet_{sh+1:02d}.png")
        print(f"  sheet_{sh+1:02d}.png", flush=True)

    with open(out / "timeline.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["sheet", "cell", "frame", "timecode", "state", "source"])
        w.writeheader()
        w.writerows(rows_csv)

    if not args.keep_frames:
        for f in thumbs:
            f.unlink()
        frames_dir.rmdir()

    print(f"\n{len(thumbs)} thumbnails -> {n_sheets} sheets in {out}")
    print("Reply with ranges like:  1:23:45-1:24:10 earth   (or 'space')")
    return 0


if __name__ == "__main__":
    sys.exit(main())
