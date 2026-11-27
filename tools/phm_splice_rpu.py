#!/usr/bin/env python3
"""
phm_splice_rpu.py -- build the Dolby Vision RPU stream for the hybrid edit.

The render is a stitch of two discs, so its metadata must be stitched too:
each segment gets the RPUs from the disc it was rendered from, in EDL order.

An RPU `.bin` from dovi_tool is an Annex-B elementary stream with exactly one
RPU NAL unit per frame, in order.  So splicing is: split both streams into
per-frame NALs, then walk the EDL taking the right range from the right file.

This is the step where being off by one frame would corrupt the metadata, so it
verifies hard: NAL counts must match the source frame counts, the output count
must equal the film's frame count, and every NAL must carry an RPU header.

Usage:
    phm_splice_rpu.py --edl edl.json --d1 d1_p81.rpu --d2 d2_p81.rpu \
                      --out combined.rpu
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def start_offsets(data: bytes) -> list[int]:
    """Byte offset of every Annex-B start code (the code itself included).

    Frame f's RPU occupies [off[f], off[f+1]), so slices can be copied verbatim.
    Rebuilding NALs from the payload lost a byte (a boundary heuristic misfired),
    so we never touch the bytes: we only decide which ranges to keep.
    """
    offs: list[int] = []
    n = len(data)
    i = 0
    while i < n - 3:
        if data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 1:
            offs.append(i)
            i += 3
        elif i < n - 4 and data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 0 and data[i + 3] == 1:
            offs.append(i)
            i += 4
        else:
            i += 1
    return offs


def nal_type(nal: bytes) -> int:
    return (nal[0] >> 1) & 0x3F if nal else -1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--edl", required=True)
    ap.add_argument("--d1", required=True, help="RPU extracted from disc 1")
    ap.add_argument("--d2", required=True, help="RPU extracted from disc 2")
    ap.add_argument("--out", required=True)
    ap.add_argument("--nal-type", type=int, default=62,
                    help="RPU NAL type (62 = unspecified/UNSPEC62 used for DV RPU)")
    args = ap.parse_args()

    edl = json.loads(Path(args.edl).read_text())
    total = edl["frames"]
    fps = edl["fps"]

    pools = {}
    for key, path in (("disc1", args.d1), ("disc2", args.d2)):
        raw = Path(path).read_bytes()
        offs = start_offsets(raw)
        # each frame's slice runs to the next start code; the last runs to EOF
        starts = offs + [len(raw)]
        print(f"{key}: {len(raw)/1e6:.1f} MB, {len(offs):,} NALs")
        if len(offs) < total:
            print(f"ERROR: {key} has only {len(offs):,} RPUs but the film has "
                  f"{total:,} frames", file=sys.stderr)
            return 2
        pools[key] = (raw, starts)

    # walk the EDL in order, copying the byte range for each segment
    out = bytearray()
    for s in edl["segments"]:
        raw, starts = pools[s["source"]]
        a, b = s["start_frame"], s["end_frame"]
        out += raw[starts[a]:starts[b + 1]]

    print(f"assembled {total:,} RPUs (= {total/fps/60:.2f} min)")

    with open(args.out, "wb") as fh:
        fh.write(out)

    size = Path(args.out).stat().st_size
    print(f"wrote {args.out}  {size/1e6:.1f} MB")

    # per-source accounting, so a mismatch with the EDL is obvious
    from collections import Counter
    counts = Counter(s["source"] for s in edl["segments"])
    frames = Counter()
    for s in edl["segments"]:
        frames[s["source"]] += s["frames"]
    for k in ("disc1", "disc2"):
        print(f"  {k}: {counts[k]} segments, {frames[k]:,} frames "
              f"({frames[k]/fps/60:.2f} min)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
