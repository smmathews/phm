#!/usr/bin/env python3
"""
phm_sheets.py -- contact sheet + recommendation for every transition window.

For each proposed window it:
  * measures the D1 matte height across the window (from the saved bands trace),
  * decides whether the matte actually ANIMATES there (a real bleed transition)
    or is flat (a plain hard cut, where dragging in D1 would be actively wrong
    because it would show 1.78 framing on space frames),
  * recommends a tightened window around the animated frames,
  * renders a labelled 4x3 contact sheet so a human can confirm.

Why tightening matters: any frame inside a window is sourced from D1, uncropped.
On a space frame that means 1.78 instead of D2's 1.43 -- which breaks the one rule
this edit exists to honour. So windows should hug the matte animation only.

Usage:
    phm_sheets.py --overrides overrides.csv --bands d1.bands.npz --mkv d1.mkv \
                  --out work/review/sheets --fps 23.976
"""
from __future__ import annotations

import argparse
import csv
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

TILE_W, TILE_H = 480, 270
COLS, ROWS = 4, 3
NFRAMES = COLS * ROWS


def plateau(v: np.ndarray, quantum: float):
    x = np.rint(v).astype(np.int32)
    x = x[x > 6]
    if x.size == 0:
        return None
    vals, counts = np.unique(x, return_counts=True)
    cand = vals[counts >= max(3, 0.002 * x.size)]
    best, bc = None, 0
    for c in cand:
        near = np.abs(vals - c) <= quantum
        tot = int(counts[near].sum())
        if tot > bc:
            bc, best = tot, int(c)
    return best


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--overrides", required=True)
    ap.add_argument("--bands", required=True)
    ap.add_argument("--mkv", required=True)
    ap.add_argument("--out", default="work/review/sheets")
    ap.add_argument("--fps", type=float, default=24000 / 1001)
    ap.add_argument("--pad", type=float, default=0.35,
                    help="context either side, as a fraction of window length")
    ap.add_argument("--no-sheets", action="store_true")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "_frames"
    tmp.mkdir(exist_ok=True)

    z = np.load(args.bands)
    H = int(z["raster"][1])
    sh = int(z["src_h"])
    q = sh / H
    top_px = z["top_h"].astype(np.float64) * q
    bot_px = z["bot_h"].astype(np.float64) * q
    matte = np.maximum(top_px, bot_px)          # letterbox thickness
    plate = plateau(matte, q) or 0
    lo_int, hi_int = 0.15 * plate, 0.85 * plate  # "mid-animation" band
    print(f"matte plateau = {plate}px, animation band = {lo_int:.0f}..{hi_int:.0f}px")

    rows = list(csv.DictReader(open(args.overrides)))
    recs = []
    for n, r in enumerate(rows):
        a, b = int(r["start_frame"]), int(r["end_frame"])
        pad = max(6, int((b - a + 1) * args.pad))
        lo, hi = max(0, a - pad), min(len(matte) - 1, b + pad)
        seg = matte[lo:hi + 1]
        animated = (seg > lo_int) & (seg < hi_int)
        n_anim = int(animated.sum())

        if n_anim >= 2:
            idx = np.where(animated)[0]
            ta = int(lo + idx[0]) - 2
            tb = int(lo + idx[-1]) + 2
            ta, tb = max(0, ta), min(len(matte) - 1, tb)
            verdict = "KEEP (matte animates)"
            note = f"{n_anim} mid-matte frames; tighten to {ta}-{tb}"
        elif n_anim == 1:
            idx = int(np.where(animated)[0][0])
            ta = max(0, lo + idx - 1)
            tb = min(len(matte) - 1, lo + idx + 1)
            verdict = "KEEP (single mid frame)"
            note = f"1 mid-matte frame; tighten to {ta}-{tb}"
        else:
            ta, tb = a, b
            verdict = "DROP (flat matte -> hard cut)"
            note = "no matte animation; window would show D1 framing on non-transition frames"

        recs.append({"idx": n, "start_frame": ta, "end_frame": tb, "kind": "transition",
                     "verdict": verdict, "old_start": a, "old_end": b,
                     "frames": tb - ta + 1, "note": note})

        if not args.no_sheets:
            total = hi - lo + 1
            step = max(1, total // NFRAMES)
            for f in tmp.glob("*.png"):
                f.unlink()
            cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y",
                   "-ss", f"{lo / args.fps:.6f}", "-i", args.mkv,
                   "-frames:v", str(total),
                   "-vf", f"select='not(mod(n\\,{step}))',scale={TILE_W}:{TILE_H}:flags=area",
                   "-fps_mode", "passthrough", str(tmp / "f%03d.png")]
            subprocess.run(cmd, capture_output=True)
            frames = sorted(tmp.glob("f*.png"))
            if not frames:
                continue
            sheet = Image.new("RGB", (COLS * TILE_W, ROWS * TILE_H), (0, 0, 0))
            dr = ImageDraw.Draw(sheet)
            for k, fp in enumerate(frames[:NFRAMES]):
                im = Image.open(fp).convert("RGB")
                cx, cy = (k % COLS) * TILE_W, (k // COLS) * TILE_H
                sheet.paste(im, (cx, cy))
                src_frame = lo + k * step
                inside = ta <= src_frame <= tb
                dr.rectangle([cx, cy, cx + TILE_W - 1, cy + TILE_H - 1],
                             outline=(255, 210, 0) if inside else (90, 90, 90))
                t = src_frame / args.fps
                dr.text((cx + 6, cy + 6),
                        f"f{src_frame}  {int(t//60):02d}:{t%60:06.3f}  "
                        f"matte {matte[src_frame]:.0f}",
                        fill=(255, 210, 0) if inside else (220, 220, 220))
            dr.text((6, ROWS * TILE_H - 20),
                    f"window {n}: old {a}-{b} -> rec {ta}-{tb}  |  {verdict}",
                    fill=(120, 255, 120))
            sheet.save(out / f"w{n:02d}_{verdict.split()[0]}_{ta}-{tb}.png")

    rec_path = out / "overrides.recommended.csv"
    with open(rec_path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(recs[0].keys()))
        w.writeheader()
        keep = [r for r in recs if r["verdict"].startswith("KEEP")]
        w.writerows(keep)
    with open(out / "recommendations.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(recs[0].keys()))
        w.writeheader()
        w.writerows(recs)

    n_keep = sum(1 for r in recs if r["verdict"].startswith("KEEP"))
    tot = sum(r["frames"] for r in recs if r["verdict"].startswith("KEEP"))
    print(f"\n{len(recs)} windows: {n_keep} keep, {len(recs)-n_keep} drop")
    print(f"kept coverage: {tot} frames = {tot/args.fps:.1f}s")
    print(f"  recommended overrides -> {rec_path}")
    for r in recs:
        flag = "+" if r["verdict"].startswith("KEEP") else "-"
        print(f" {flag} {r['idx']:>2}  old {r['old_start']:>7}-{r['old_end']:<7} "
              f"-> {r['start_frame']:>7}-{r['end_frame']:<7} {r['frames']:>4}fr "
              f"{r['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
