#!/usr/bin/env python3
"""
phm_demo.py -- cut a short preview out of a locked EDL, around a given point.

This does not re-implement the render.  It trims the real EDL to a window around
the nearest segment boundary and writes a sub-EDL that phm_render.py consumes
unchanged -- so what you watch in the preview is exactly what the master render
will do at that timecode (same sources, same passthrough/crop decisions, same
HDR treatment).

Usage:
    phm_demo.py --edl work/edl.json --frame 65734 --before 8 --after 8 \
                --out-edl work/demo_edl.json
    python phm_render.py --edl work/demo_edl.json --out D:\\PHM\\out\\demo.mkv \
        --preset medium --crf 16 --run
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--edl", required=True)
    ap.add_argument("--frame", type=int, required=True,
                    help="frame of interest; the preview snaps to the nearest boundary")
    ap.add_argument("--before", type=float, default=8.0, help="seconds before the boundary")
    ap.add_argument("--after", type=float, default=8.0, help="seconds after the boundary")
    ap.add_argument("--out-edl", required=True)
    ap.add_argument("--no-snap", action="store_true",
                    help="centre the window on --frame instead of the nearest boundary")
    args = ap.parse_args()

    edl = json.loads(Path(args.edl).read_text())
    fps = edl["fps"]
    segs = edl["segments"]

    centre = args.frame
    if not args.no_snap:
        starts = [s["start_frame"] for s in segs if s["start_frame"] > 0]
        if starts:
            centre = min(starts, key=lambda f: abs(f - args.frame))

    lo = max(0, centre - int(round(args.before * fps)))
    hi = min(edl["frames"] - 1, centre + int(round(args.after * fps)))

    out = []
    for s in segs:
        a, b = max(s["start_frame"], lo), min(s["end_frame"], hi)
        if b < a:
            continue
        t = dict(s)
        # rebase into the clip's own 0-based timeline; keep the absolute source
        # frame so the renderer still knows where to seek
        t["src_start_frame"] = a
        t["start_frame"], t["end_frame"] = a - lo, b - lo
        t["frames"] = b - a + 1
        t["start_tc"] = f"{(a-lo)/fps:.3f}s"
        t["end_tc"] = f"{(b-lo+1)/fps:.3f}s"
        out.append(t)

    sub = {
        "fps": fps,
        "frames": hi - lo + 1,
        "strategy": edl.get("strategy"),
        "sources": edl["sources"],
        "geometry": edl["geometry"],
        "stats": {"segments": len(out)},
        "segments": out,
        "preview": {"centre_boundary": centre, "lo": lo, "hi": hi},
    }
    Path(args.out_edl).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_edl).write_text(json.dumps(sub, indent=2))

    print(f"preview {lo}-{hi}  ({(hi-lo+1)/fps:.2f}s)  boundary at frame {centre} "
          f"({centre/fps:.2f}s)")
    print(f"{'kind':<11} {'source':<7} {'action':<12} {'frames':>7}  range")
    for s in out:
        print(f"{s['kind']:<11} {s['source']:<7} {s['action']:<12} {s['frames']:>7}  "
              f"{s['start_frame']}-{s['end_frame']}")
    print(f"\n-> {args.out_edl}")
    print(f"render: python phm_render.py --edl {args.out_edl} --out <demo.mkv> "
          f"--preset medium --crf 16 --run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
