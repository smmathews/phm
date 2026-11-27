#!/usr/bin/env python3
"""Turn the published Project Hail Mary cut list into a local two-source EDL."""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
from fractions import Fraction
from pathlib import Path

FPS = Fraction(24000, 1001)
CANVAS = (3840, 2160)
TOTAL_FRAMES = 225_177
PUBLISHED = Path(__file__).resolve().parent.parent / "timings.csv"
DISC = {("earth", "1 (16:9)"): "disc1", ("space", "2 (1.43)"): "disc2"}


def read_segments(path: Path) -> list[dict]:
    segments = []
    next_frame = 0
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            i = len(segments)
            try:
                index = int(row["index"])
                start, end, frames = (int(row[k]) for k in ("start_frame", "end_frame", "frames"))
                kind = row["kind"]
                source = DISC[kind, row["disc"]]
            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(f"{path}: invalid fields in segment {i}: {e}") from e
            if index != i or start != next_frame or not start <= end < TOTAL_FRAMES or frames != end - start + 1:
                raise ValueError(f"{path}: segment {i} is not a valid contiguous frame range")
            segments.append({"id": i, "kind": kind, "source": source, "action": "passthrough",
                             "start_frame": start, "end_frame": end, "frames": frames})
            next_frame = end + 1
    if next_frame != TOTAL_FRAMES:
        raise ValueError(f"{path}: expected coverage of {TOTAL_FRAMES:,} frames; got {next_frame:,}")
    return segments


def check_rip(path: Path, count_frames: bool) -> None:
    count_field = "nb_read_frames" if count_frames else "nb_read_packets"
    print(f"{'Decoding frames in' if count_frames else 'Counting video packets in'} {path}", flush=True)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-count_frames" if count_frames else "-count_packets",
         "-show_entries", f"stream=codec_name,width,height,avg_frame_rate,start_time,{count_field}",
         "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if probe.returncode or probe.stderr.strip():
        raise ValueError(f"ffprobe failed for {path}: {probe.stderr.strip()}")
    try:
        stream, = json.loads(probe.stdout)["streams"]
        size = stream["width"], stream["height"]
        rate = Fraction(stream["avg_frame_rate"])
        start = Fraction(stream["start_time"])
        count = int(stream[count_field])
    except (KeyError, ValueError, ZeroDivisionError) as e:
        raise ValueError(f"{path}: could not read the first video stream's metadata and count") from e
    if stream.get("codec_name") != "hevc" or size != CANVAS or rate != FPS or abs(start) > Fraction(1, 1000):
        raise ValueError(f"{path}: expected uncropped 3840x2160 HEVC at {FPS} fps starting at zero; "
                         f"got {stream.get('codec_name')} {size[0]}x{size[1]} at {rate} fps, start {float(start):.3f}s")
    if count != TOTAL_FRAMES:
        unit = "decoded frames" if count_frames else "video packets"
        raise ValueError(f"{path}: got {count:,} {unit}, expected {TOTAL_FRAMES:,}. Check edition and playlist.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disc1", type=Path, required=True, help="standard UHD MKV (1.78 / 2.39)")
    parser.add_argument("--disc2", type=Path, required=True, help="SteelBook IMAX UHD MKV (1.43 / 2.39)")
    parser.add_argument("--timings", type=Path, default=PUBLISHED, help="cut-list CSV (default: published timings.csv)")
    parser.add_argument("--out", type=Path, required=True, help="local .json EDL to create")
    parser.add_argument("--count-frames", action="store_true", help="decode and count frames instead of scanning packets (slower)")
    args = parser.parse_args()

    try:
        sources = {f"disc{i}": path.expanduser().resolve(strict=True)
                   for i, path in enumerate((args.disc1, args.disc2), 1)}
        if any(p.suffix.lower() != ".mkv" or not p.is_file() for p in sources.values()):
            raise ValueError("both sources must be local MKV files")
        if sources["disc1"].samefile(sources["disc2"]):
            raise ValueError("disc1 and disc2 must be different files")
        out = args.out.expanduser().resolve()
        if out.suffix.lower() != ".json":
            raise ValueError("--out must name a .json file")
        if out.exists():
            raise ValueError(f"{out} already exists; choose a new EDL filename")
        segments = read_segments(args.timings)
        for path in sources.values():
            check_rip(path, args.count_frames)
        edl = {
            "fps": float(FPS), "frames": TOTAL_FRAMES, "strategy": "two-source",
            "sources": {key: str(path) for key, path in sources.items()},
            "geometry": {"canvas": CANVAS, "crop143": {"w": 3088, "h": 2160, "x": 376, "y": 0}},
            "segments": segments,
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x", encoding="utf-8") as fh:
            json.dump(edl, fh, indent=2)
            fh.write("\n")
    except (OSError, ValueError, csv.Error) as e:
        parser.exit(2, f"Error: {e}\n")
    print(f"Wrote {len(segments)} segments / {TOTAL_FRAMES:,} frames to {out}")
    print("Counts do not establish disc identity or frame alignment. Check the rips and preview the cuts.")


if __name__ == "__main__":
    main()
