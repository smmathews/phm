#!/usr/bin/env python3
"""
phm_shots.py -- hard-cut detector (shot boundaries), used to guarantee that a
source switch never lands mid-shot / mid-dissolve.

Uses ffmpeg's `scdet` filter (scene-change detection) with `metadata=mode=print`,
which gives BOTH the true source frame index and the score for every frame -- no
guesswork about index remapping.

Why we need it:
  * A switch from the 16:9 disc to the 1.43 disc changes the image WIDTH, so it
    must only ever happen on a hard cut, where the eye already expects a change.
  * This film also uses "matte leak" dissolves (the image bleeds into the scope
    bars as the ratio animates over ~20-40 frames).  Those transitions must be
    kept entirely on one source, so we need to know where the real cuts are.

Output: JSON {cuts:[frame...], scores:[{frame,score}...], threshold}.

Usage:
    phm_shots.py -i disc1.mkv -o work/disc1.shots.json --threshold 10
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

FRAME_RE = re.compile(r"^frame:\s*(\d+)")
SCORE_RE = re.compile(r"^lavfi\.scd\.score=([0-9.]+)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--input", required=True)
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--threshold", type=float, default=10.0,
                    help="scdet score threshold (scdet default 10; lower = more cuts)")
    ap.add_argument("--hwaccel", default=None, help="hwaccel for decode, e.g. cuda")
    ap.add_argument("--start", type=float, default=None)
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--scale", type=int, default=640, help="analysis width (speed)")
    args = ap.parse_args()

    import subprocess

    cmd = ["ffmpeg", "-v", "info", "-nostdin"]
    if args.hwaccel:
        cmd += ["-hwaccel", args.hwaccel]
    if args.start is not None:
        cmd += ["-ss", str(args.start)]
    cmd += ["-i", args.input]
    if args.duration is not None:
        cmd += ["-t", str(args.duration)]
    cmd += [
        "-map", "0:v:0", "-an", "-sn", "-dn",
        "-vf", f"scale={args.scale}:-2,scdet=t=0,metadata=mode=print:file=-",
        "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)

    scores: list[dict] = []
    cur = None
    for line in proc.stdout.splitlines():
        m = FRAME_RE.match(line)
        if m:
            cur = int(m.group(1))
            continue
        s = SCORE_RE.match(line)
        if s and cur is not None:
            scores.append({"frame": cur, "score": round(float(s.group(1)), 3)})
            cur = None

    cuts = [0] + [x["frame"] for x in scores if x["score"] >= args.threshold and x["frame"] > 0]
    cuts = sorted(set(cuts))
    out = {
        "input": str(Path(args.input).resolve()),
        "threshold": args.threshold,
        "frames_scored": len(scores),
        "cuts": cuts,
        "n_cuts": len(cuts),
        "scores": scores,
    }
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(out, indent=2))
    print(f"{args.input}: {len(cuts)} cuts (scdet >= {args.threshold}) -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
