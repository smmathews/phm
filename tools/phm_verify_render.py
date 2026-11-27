#!/usr/bin/env python3
"""
phm_verify_render.py -- check the finished render against the map, per segment.

Samples a few frames inside every segment and asserts the geometry the segment
was supposed to get: space = pillarboxed and NOT letterboxed; earth = letterboxed
and NOT pillarboxed.  Both tests are symmetric, so a dark edge in the picture is
not mistaken for a matte.

Usage: phm_verify_render.py --edl edl.json --mkv out.mkv [--per-seg 3]
"""
from __future__ import annotations
import argparse, json, subprocess, sys
from pathlib import Path
import numpy as np

W, H = 480, 270
BLACK = 20


def grab(mkv, ts):
    cmd = ["ffmpeg", "-v", "error", "-nostdin",
           "-ss", f"{ts:.6f}", "-i", mkv, "-frames:v", "1",
           "-vf", f"scale={W}:{H}:flags=area,format=gray",
           "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    b = subprocess.run(cmd, capture_output=True).stdout
    if len(b) < W * H:
        return None
    return np.frombuffer(b[:W * H], dtype=np.uint8).reshape(H, W)


def bars(img):
    def lead(a):
        m = a > BLACK
        return int(np.where(m, np.arange(len(a)), len(a)).min())
    r, c = img.max(axis=1), img.max(axis=0)
    return lead(r), lead(r[::-1]), lead(c), lead(c[::-1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edl", required=True)
    ap.add_argument("--mkv", required=True)
    ap.add_argument("--per-seg", type=int, default=3)
    args = ap.parse_args()

    edl = json.loads(Path(args.edl).read_text())
    fps = edl["fps"]
    segs = edl["segments"]
    px = 3840 / W
    pillar_exp = 376 / px
    lb_exp = 276 / px
    tol = 5

    def near(v, target):
        return abs(v - target) <= tol

    fails = []
    print(f"{'seg':>3} {'kind':<6} {'source':<6} {'samples':>7}  result")
    for s in segs:
        a, b = s["start_frame"], s["end_frame"]
        n = b - a + 1
        if n <= 4:
            picks = [(a + b) // 2]
        elif args.per_seg >= 3:
            picks = [a + 2, (a + b) // 2, b - 2]
        else:
            picks = [a + 2, b - 2]
        picks = [p for p in picks if a <= p <= b]

        bad = []
        for f in picks:
            img = grab(args.mkv, f / fps)
            if img is None:
                bad.append((f, "grab failed")); continue
            t, bo, l, r = bars(img)
            if s["kind"] == "space":
                if near(t, lb_exp) and near(bo, lb_exp):
                    bad.append((f, f"letterboxed {t}/{bo} (should be full height)"))
                if max(l, r) < pillar_exp - tol:
                    bad.append((f, f"no pillarbox l/r={l}/{r} (should be ~{pillar_exp:.0f})"))
            else:
                if near(l, pillar_exp) and near(r, pillar_exp):
                    bad.append((f, f"pillarboxed {l}/{r} (should be full width)"))
                if max(t, bo) < lb_exp - tol:
                    bad.append((f, f"no letterbox t/b={t}/{bo} (should be ~{lb_exp:.0f})"))
        ok = not bad
        if not ok:
            fails.append((s, bad))
        print(f"{s['id']:>3} {s['kind']:<6} {s['source']:<6} {len(picks):>7}  "
              f"{'OK' if ok else 'FAIL ' + bad[0][1]}")

    print()
    if fails:
        print(f"FAIL: {len(fails)} of {len(segs)} segments wrong")
        return 1
    print(f"PASS: all {len(segs)} segments match the map "
          f"({sum(1 for s in segs if s['kind']=='space')} space, "
          f"{sum(1 for s in segs if s['kind']=='earth')} earth)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
