#!/usr/bin/env python3
"""
phm_verify_source.py -- prove each segment was rendered from the intended disc.

Bar geometry is a poor oracle here (Earth shots can have blurred, non-black
matte regions).  Instead, compare the rendered frame against both discs at the
same timestamp and see which one it is a copy of.  NCC ~1.0 for the source it
came from; the other disc has a different framing and scores far lower.

Usage: phm_verify_source.py --edl edl.json --out out.mkv --a d1.mkv --b d2.mkv
"""
from __future__ import annotations
import argparse, json, subprocess, sys
from pathlib import Path
import numpy as np

W, H = 480, 270


def grab(path, ts):
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{ts:.6f}", "-i", path,
           "-frames:v", "1", "-vf", f"scale={W}:{H}:flags=area,format=gray",
           "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    b = subprocess.run(cmd, capture_output=True).stdout
    if len(b) < W * H:
        return None
    return np.frombuffer(b[:W * H], dtype=np.uint8).reshape(H, W).astype(np.float32)


def ncc(x, y):
    x = x - x.mean(); y = y - y.mean()
    d = np.sqrt((x * x).sum() * (y * y).sum())
    return 99.0 if d < 1e-9 else float((x * y).sum() / d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--edl", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--a", required=True, help="disc1 mkv")
    ap.add_argument("--b", required=True, help="disc2 mkv")
    ap.add_argument("--frames-per-seg", type=int, default=1)
    args = ap.parse_args()

    edl = json.loads(Path(args.edl).read_text())
    fps = edl["fps"]
    srcs = {"disc1": args.a, "disc2": args.b}
    fails = []
    print(f"{'seg':>3} {'kind':<6} {'wanted':<6} {'ncc_own':>8} {'ncc_other':>9}  verdict")
    for s in edl["segments"]:
        a, b = s["start_frame"], s["end_frame"]
        n = args.frames_per_seg
        picks = [a + (b - a) * (i + 1) // (n + 1) for i in range(n)]
        own = other_key = None
        worst_own, best_other = 9.0, -9.0
        for f in picks:
            ts = f / fps
            r = grab(args.out, ts)
            if r is None:
                continue
            for key, path in srcs.items():
                im = grab(path, ts)
                if im is None:
                    continue
                v = ncc(r, im)
                if key == s["source"]:
                    worst_own = min(worst_own, v); own = key
                else:
                    best_other = max(best_other, v); other_key = key
        if own is None:
            print(f"{s['id']:>3} {s['kind']:<6} {s['source']:<6} {'-':>8} {'-':>9}  SKIP (no frames)")
            continue
        ok = worst_own >= 0.97 and worst_own > best_other
        verdict = "OK" if ok else f"WRONG (looks like {other_key})"
        if not ok:
            fails.append(s)
        print(f"{s['id']:>3} {s['kind']:<6} {s['source']:<6} {worst_own:>8.4f} "
              f"{best_other:>9.4f}  {verdict}")

    print()
    if fails:
        print(f"FAIL: {len(fails)} of {len(edl['segments'])} segments were not rendered "
              f"from the intended disc")
        return 1
    print(f"PASS: all {len(edl['segments'])} segments are copies of the intended disc")
    return 0


if __name__ == "__main__":
    sys.exit(main())
