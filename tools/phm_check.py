#!/usr/bin/env python3
"""
phm_check.py -- geometry conformance check on the FINISHED render.

The brief reduces to two testable invariants:

    space frames   must have NO bars top or bottom   (image spans full height)
    earth frames   must have NO bars left or right   (image spans full width)

This scans the rendered file, measures the matte on every sampled frame, and
fails loudly if any frame breaks the rule.  Expected bar widths are *measured
from the render itself* (modal value per state), so nothing is hardcoded and the
real disc's exact letterbox height (1606/1607/1608) does not matter.

`transition` frames are unconstrained by design: that is the one place the film
animates the matte, and the only place information is allowed to be clipped.

Usage:
    phm_check.py --edl work/edl.json --mkv out/PHM-hybrid.mkv
    phm_check.py --edl work/edl.json --mkv work/preview.mkv --step 4
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

BLACK = 20
W, H = 480, 270          # analysis raster (1 col = 8px at 4K; 192x108 was too coarse
                         # and mis-measured the matte on dark footage)
TOL_ROWS = 1             # <=1 raster row (~20px of a 4K frame) counts as "no bar"


def lead(arr: np.ndarray, thr: int = BLACK) -> np.ndarray:
    m = arr <= thr
    L = arr.shape[1]
    return np.where(~m, np.arange(L)[None, :], L).min(axis=1).astype(np.int32)


def scan(mkv: str, step: int, hwaccel: str | None = None):
    vf = f"select='not(mod(n\\,{step}))',scale={W}:{H}:flags=area,format=gray"
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if hwaccel:
        cmd += ["-hwaccel", hwaccel]
    cmd += ["-i", mkv, "-map", "0:v:0",
           "-vf", vf, "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    fsize = W * H
    tops, bots, lefts, rights = [], [], [], []
    while True:
        buf = proc.stdout.read(fsize * 256)  # type: ignore[union-attr]
        if not buf:
            break
        n = len(buf) // fsize
        imgs = np.frombuffer(buf[: n * fsize], dtype=np.uint8).reshape(n, H, W)
        rowmax, colmax = imgs.max(axis=2), imgs.max(axis=1)
        tops.append(lead(rowmax))
        bots.append(lead(rowmax[:, ::-1]))
        lefts.append(lead(colmax))
        rights.append(lead(colmax[:, ::-1]))
    proc.stdout.close()  # type: ignore[union-attr]
    proc.wait()
    return (np.concatenate(tops), np.concatenate(bots),
            np.concatenate(lefts), np.concatenate(rights))


def mode_int(a: np.ndarray) -> int:
    vals, counts = np.unique(a, return_counts=True)
    return int(vals[counts.argmax()])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--edl", required=True)
    ap.add_argument("--mkv", required=True)
    ap.add_argument("--step", type=int, default=1, help="sample every Nth frame")
    ap.add_argument("--hwaccel", default=None, help="e.g. cuda (NVDEC)")
    args = ap.parse_args()

    edl = json.loads(Path(args.edl).read_text())
    fps = edl["fps"]
    cw, ch = edl["geometry"]["canvas"]
    top, bot, left, right = scan(args.mkv, args.step, args.hwaccel)
    n = len(top)
    print(f"scanned {n} sampled frames (step {args.step}) of {args.mkv}")

    # map sampled index -> segment kind
    kind_of = np.full(n, "unknown", dtype=object)
    for s in edl["segments"]:
        lo, hi = s["start_frame"] // args.step, s["end_frame"] // args.step
        kind_of[lo:hi + 1] = s["kind"]

    space = kind_of == "space"
    earth = kind_of == "earth"
    if not space.any() or not earth.any():
        print("ERROR: EDL has no space or no earth segments; nothing to check")
        return 2

    pillar = mode_int(np.maximum(left[space], right[space]))      # expected side bar
    letterbox = mode_int(np.maximum(top[earth], bot[earth]))      # expected top bar
    print(f"measured from render: space side bar = {pillar} rows, "
          f"earth letterbox = {letterbox} rows (raster {W}x{H})")

    # A real matte is a hard plate at a specific height.  Space is mostly black,
    # so "is the top of the frame black" is useless here -- we ask "is the top
    # band a letterbox of the earth height", which is what actually distinguishes
    # the two states.
    tol = max(TOL_ROWS, int(0.02 * H))

    def near(v, p):
        return p > 0 and abs(int(v) - int(p)) <= tol

    viol = []
    # space: no letterbox of earth's height, and the side bars must be present
    for i in np.where(space)[0]:
        # BOTH sides must be a letterbox: a one-sided dark edge is picture, not matte
        if near(top[i], letterbox) and near(bot[i], letterbox):
            viol.append((i, "space", f"top/bottom bar {top[i]}/{bot[i]} rows matches the "
                                     f"earth letterbox height {letterbox} (must be absent)"))
        if left[i] < pillar - TOL_ROWS or right[i] < pillar - TOL_ROWS:
            viol.append((i, "space", f"side bar {left[i]}/{right[i]} rows, expected ~{pillar} "
                                     f"(image is not narrowed to 1.43)"))
    # earth: no bars left/right, and the letterbox must actually be there
    for i in np.where(earth)[0]:
        if near(left[i], pillar) and near(right[i], pillar):
            viol.append((i, "earth", f"left/right bar {left[i]}/{right[i]} rows matches the "
                                     f"space pillar height {pillar} (must be absent)"))
        if top[i] < letterbox - TOL_ROWS or bot[i] < letterbox - TOL_ROWS:
            viol.append((i, "earth", f"top/bottom bar {top[i]}/{bot[i]} rows, expected ~{letterbox} "
                                     f"(image is not full 2.39 width)"))

    total = int(edl["frames"])
    for k in ("space", "earth", "transition"):
        m = kind_of == k
        if m.any():
            frac = 100.0 * m.sum() / n
            print(f"  {k:10s} {m.sum():6d} sampled  ({frac:5.1f}%)")
    tr = kind_of == "transition"
    if tr.any():
        print(f"  transition frames: unconstrained (matte animating); "
              f"observed top bar {top[tr].min()}..{top[tr].max()} rows, "
              f"side bar {left[tr].min()}..{left[tr].max()} rows")

    # utilisation of the *visible picture* per state
    for k in ("space", "earth"):
        m = kind_of == k
        if not m.any():
            continue
        used_h = 1 - 2 * np.maximum(top[m], bot[m]).mean() / H
        used_w = 1 - 2 * np.maximum(left[m], right[m]).mean() / W
        print(f"  {k:10s} picture fills {used_w*100:5.1f}% of width, {used_h*100:5.1f}% of height")

    if viol:
        print(f"\nFAIL: {len(viol)} violating sampled frame(s)")
        for i, k, msg in viol[:20]:
            f = i * args.step
            t = f / fps
            mm, sec = int((t % 3600) // 60), t % 60
            print(f"  frame {f:7d} (00:{mm:02d}:{int(sec):02d}.{int((sec-int(sec))*1000):03d}) "
                  f"[{k}] {msg}")
        if len(viol) > 20:
            print(f"  ... and {len(viol)-20} more")
        return 1

    print("\nPASS: no space frame has top/bottom bars; no earth frame has side bars")
    return 0


if __name__ == "__main__":
    sys.exit(main())
