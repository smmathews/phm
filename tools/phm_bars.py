#!/usr/bin/env python3
"""
phm_bars.py -- frame-accurate matte/letterbox geometry detector.

This is the primary signal for "definitive timings". Instead of guessing which
shot is "space" vs "earth", we measure the matte the disc itself bakes in:

    state      bars                                  what it means on these discs
    --------   -----------------------------------   ---------------------------
    full       none                                  1.78:1 space   (disc 1)
    scope      top+bottom                            2.39:1 earth   (both discs)
    tall       left+right, full height               1.43:1 space   (disc 2)
    window     top+bottom AND left+right             scope inside a 1.43 container (disc 2)
    black      (luma ~0 everywhere)                  fade / cut to black

Method: decode once at a small raster, take per-row / per-column MAX luma, and
measure how far a pure-black band extends in from each edge.

Why PLATEAUS, not thresholds: a real matte is a hard plate, so hundreds of frames
measure the *same* height (276px for 2.39, 433px for the windowboxed earth).  A
dark image edge -- and this film is 3/4 dark space -- measures arbitrary heights
that scatter.  Classifying by "height is on the plateau AND the band is black"
is what stops dark space footage from being read as a letterbox.  The naive
"is the band dark" test misclassified 12-18% of this film.

Robustness: 5-frame temporal median per flag, then run-length smoothing.

Usage:
    phm_bars.py -i disc1.mkv -o work/d1.bars.json --dump-bands work/d1.bands.npz
    phm_bars.py -i disc1.mkv -o work/d1.bars.json --hwaccel cuda
    phm_bars.py -i disc1.mkv -o work/d1.bars.json --from-bands work/d1.bands.npz
        ^ re-derive states from a saved trace with no decode (seconds, not hours)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

DEFAULT_W, DEFAULT_H = 256, 144
BLACK = 20
MIN_BAND_FRAC = 0.06
MIN_RUN = 12
MEDIAN_WIN = 5


def ffprobe(path: str) -> dict:
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
           "stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,duration,"
           "pix_fmt,color_transfer,color_primaries,color_space,color_range,codec_name",
           "-of", "json", path]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return json.loads(out)["streams"][0]


def parse_rate(s: str) -> float:
    if not s:
        return 24000 / 1001
    if "/" in s:
        a, b = s.split("/")
        return float(a) / float(b) if float(b) else 24000 / 1001
    return float(s)


def tc(frame: int, fps: float) -> str:
    s = frame / fps
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    return f"{h:02d}:{m:02d}:{s % 60:06.3f}"


def lead_run(arr: np.ndarray, thresh: float = BLACK) -> np.ndarray:
    """For each row of arr (n, L), count leading values <= thresh."""
    m = arr <= thresh
    L = arr.shape[1]
    return np.where(~m, np.arange(L)[None, :], L).min(axis=1).astype(np.int32)


def temporal_median(flags: np.ndarray, win: int) -> np.ndarray:
    if win <= 1 or len(flags) < win:
        return flags
    pad = win // 2
    padded = np.pad(flags, ((pad, pad), (0, 0)), mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(padded, win, axis=0)
    return (np.median(view, axis=-1) > 0.5).astype(np.uint8)


def plateau_height(values_px: np.ndarray, quantum: float) -> int | None:
    """The characteristic matte height for one edge (see module docstring)."""
    v = np.rint(values_px).astype(np.int32)
    v = v[v > 6]
    if v.size == 0:
        return None
    vals, counts = np.unique(v, return_counts=True)
    cand = vals[counts >= max(3, 0.002 * v.size)]
    best, best_c = None, 0
    for c in cand:
        near = np.abs(vals - c) <= quantum
        tot = int(counts[near].sum())
        if tot > best_c:
            best_c, best = tot, int(c)
    return best if best_c >= 0.02 * v.size else None


def derive_states(top_px, bot_px, left_px, right_px, band_luma, dark,
                  src_w, src_h, raster_h, median_win):
    quantum = max(2.0, src_h / raster_h)
    tol = 1.2 * quantum
    tmax, bmax, lmax, rmax = band_luma
    plates = {
        "top": plateau_height(top_px, quantum),
        "bot": plateau_height(bot_px, quantum),
        "left": plateau_height(left_px, quantum),
        "right": plateau_height(right_px, quantum),
    }

    def has_bar(v, p, band):
        if p is None:
            return np.zeros(len(v), bool)
        return (np.abs(v - p) <= tol) & (band <= BLACK)

    flags = np.stack([
        has_bar(top_px, plates["top"], tmax),
        has_bar(bot_px, plates["bot"], bmax),
        has_bar(left_px, plates["left"], lmax),
        has_bar(right_px, plates["right"], rmax),
    ], axis=1).astype(np.uint8)
    flags = temporal_median(flags, median_win)

    states: list[str] = []
    n_irregular = 0
    for i in range(len(dark)):
        if dark[i]:
            states.append("black")
            continue
        t, b, l, r = flags[i]
        if t and b and l and r:
            states.append("window")
        elif t and b:
            states.append("scope")
        elif l and r:
            states.append("tall")
        elif not (t or b or l or r):
            states.append("full")
        else:
            states.append("irregular")
            n_irregular += 1
    return states, n_irregular, plates


def smooth_runs(states: list[str], min_run: int) -> list[tuple[str, int, int]]:
    runs: list[list] = []
    for i, s in enumerate(states):
        if runs and runs[-1][0] == s:
            runs[-1][2] = i + 1
        else:
            runs.append([s, i, i + 1])
    changed, guard = True, 0
    while changed and guard < 50:
        changed, guard = False, guard + 1
        i = 0
        while i < len(runs):
            s, a, b = runs[i]
            if b - a >= min_run or len(runs) == 1:
                i += 1
                continue
            prev_len = (runs[i - 1][2] - runs[i - 1][1]) if i > 0 else -1
            next_len = (runs[i + 1][2] - runs[i + 1][1]) if i + 1 < len(runs) else -1
            if prev_len >= next_len and i > 0:
                runs[i - 1][2] = b
            elif i + 1 < len(runs):
                runs[i + 1][1] = a
            else:
                i += 1
                continue
            runs.pop(i)
            if 0 < i < len(runs) and runs[i - 1][0] == runs[i][0]:
                runs[i - 1][2] = runs[i][2]
                runs.pop(i)
            changed = True
    return [(s, a, b) for s, a, b in runs]


def build_report(input_path, fps, nread, src_w, src_h, W, H, runs, plates,
                 n_irregular, note=None):
    out = {
        "input": str(Path(input_path).resolve()),
        "fps": fps, "frames": nread, "duration_s": nread / fps,
        "src_width": src_w, "src_height": src_h,
        "analysis_raster": [W, H], "plateaus": plates,
        "band_thresholds": {
            "black_luma": BLACK, "min_band_frac": MIN_BAND_FRAC,
            "min_band_px_v": round(MIN_BAND_FRAC * src_h, 1),
            "min_band_px_h": round(MIN_BAND_FRAC * src_w, 1),
        },
        "irregular_frames": int(n_irregular),
        "runs": [{"state": st, "start": a, "end": b - 1, "frames": b - a,
                  "start_tc": tc(a, fps), "end_tc": tc(b, fps),
                  "seconds": round((b - a) / fps, 3)} for st, a, b in runs],
        "counts": {},
    }
    for st, a, b in runs:
        out["counts"][st] = out["counts"].get(st, 0) + (b - a)
    out["counts_s"] = {k: round(v / fps, 1) for k, v in out["counts"].items()}
    if note:
        out["note"] = note
    return out


STATE_IDS = {n: i for i, n in enumerate(
    ["full", "scope", "tall", "window", "black", "irregular"])}


def emit(args, states, runs, plates, n_irregular, fps, src_w, src_h, W, H, note=None):
    rep = build_report(args.input, fps, len(states), src_w, src_h, W, H,
                       runs, plates, n_irregular, note)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(rep, indent=2))
    if args.dump_states:
        np.save(args.dump_states, np.array([STATE_IDS[x] for x in states], dtype=np.uint8))
    print(f"{args.input}: {len(states)} frames @ {fps:.4f} fps = "
          f"{len(states)/fps/60:.1f} min", file=sys.stderr)
    print(f"  {len(runs)} runs -> {args.output}", file=sys.stderr)
    for k, v in rep["counts_s"].items():
        print(f"    {k:9s} {v:8.1f} s  ({v/(len(states)/fps)*100:5.1f}%)", file=sys.stderr)
    if n_irregular:
        print(f"  irregular frames: {n_irregular}", file=sys.stderr)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--input", required=True)
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--width", type=int, default=DEFAULT_W)
    ap.add_argument("--height", type=int, default=DEFAULT_H)
    ap.add_argument("--min-run", type=int, default=MIN_RUN)
    ap.add_argument("--median-win", type=int, default=MEDIAN_WIN)
    ap.add_argument("--hwaccel", default=None,
                    help="hwaccel for decode, e.g. cuda (NVDEC measured ~2.2x faster)")
    ap.add_argument("--from-bands", default=None,
                    help="re-derive states from a saved .bands.npz with no decode")
    ap.add_argument("--dump-states", default=None)
    ap.add_argument("--dump-bands", default=None)
    ap.add_argument("--start", type=float, default=None, help="seconds (debug)")
    ap.add_argument("--duration", type=float, default=None, help="seconds (debug)")
    args = ap.parse_args()

    # ------------------------------------------------ re-derive from saved trace
    if args.from_bands:
        z = np.load(args.from_bands)
        W, H = int(z["raster"][0]), int(z["raster"][1])
        src_w, src_h = int(z["src_w"]), int(z["src_h"])
        fps = float(z["fps"])
        px_h, px_w = src_h / H, src_w / W
        top_px = z["top_h"].astype(np.float64) * px_h
        bot_px = z["bot_h"].astype(np.float64) * px_h
        left_px = z["left_h"].astype(np.float64) * px_w
        right_px = z["right_h"].astype(np.float64) * px_w
        dark = (z["mean"] < 18.0) if "mean" in z else (z["pic_max"] < 20)
        states, n_irregular, plates = derive_states(
            top_px, bot_px, left_px, right_px,
            (z["top_max"], z["bot_max"], z["left_max"], z["right_max"]),
            dark, src_w, src_h, H, args.median_win)
        runs = smooth_runs(states, args.min_run)
        emit(args, states, runs, plates, n_irregular, fps, src_w, src_h, W, H,
             note=f"re-derived from {Path(args.from_bands).name}")
        return 0

    # ------------------------------------------------------------------- decode
    meta = ffprobe(args.input)
    fps = parse_rate(meta.get("avg_frame_rate") or meta.get("r_frame_rate"))
    src_w, src_h = int(meta["width"]), int(meta["height"])
    W, H = args.width, args.height

    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if args.hwaccel:
        cmd += ["-hwaccel", args.hwaccel]
    if args.start is not None:
        cmd += ["-ss", str(args.start)]
    cmd += ["-i", args.input]
    if args.duration is not None:
        cmd += ["-t", str(args.duration)]
    cmd += ["-map", "0:v:0", "-an", "-sn", "-dn",
            "-vf", f"scale={W}:{H}:flags=area,format=gray",
            "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    fsize = W * H
    chunk = 512
    band_r = max(2, int(H * MIN_BAND_FRAC))
    band_c = max(2, int(W * MIN_BAND_FRAC))

    tops, bots, lefts, rights, means = [], [], [], [], []
    tmax, bmax, lmax, rmax, pmax = [], [], [], [], []
    prow, pcol = [], []
    nread = 0
    try:
        while True:
            buf = proc.stdout.read(fsize * chunk)  # type: ignore[union-attr]
            if not buf:
                break
            n = len(buf) // fsize
            if n == 0:
                break
            imgs = np.frombuffer(buf[: n * fsize], dtype=np.uint8).reshape(n, H, W)
            rowmax, colmax = imgs.max(axis=2), imgs.max(axis=1)
            tops.append(lead_run(rowmax))
            bots.append(lead_run(rowmax[:, ::-1]))
            lefts.append(lead_run(colmax))
            rights.append(lead_run(colmax[:, ::-1]))
            means.append(imgs.mean(axis=(1, 2)))
            tmax.append(imgs[:, :band_r, :].max(axis=(1, 2)))
            bmax.append(imgs[:, H - band_r:, :].max(axis=(1, 2)))
            lmax.append(imgs[:, :, :band_c].max(axis=(1, 2)))
            rmax.append(imgs[:, :, W - band_c:].max(axis=(1, 2)))
            pmax.append(imgs[:, H // 4: 3 * H // 4, W // 4: 3 * W // 4].max(axis=(1, 2)))
            prow.append(rowmax)
            pcol.append(colmax)
            nread += n
            if nread % 5000 < chunk:
                print(f"  ... {nread} frames", file=sys.stderr, flush=True)
    finally:
        proc.stdout.close()  # type: ignore[union-attr]
        proc.wait()

    if nread == 0:
        print("ERROR: no frames decoded", file=sys.stderr)
        return 2

    top = np.concatenate(tops)
    bot = np.concatenate(bots)
    left = np.concatenate(lefts)
    right = np.concatenate(rights)
    mean = np.concatenate(means)
    band_luma = {
        "top_max": np.concatenate(tmax).astype(np.uint8),
        "bot_max": np.concatenate(bmax).astype(np.uint8),
        "left_max": np.concatenate(lmax).astype(np.uint8),
        "right_max": np.concatenate(rmax).astype(np.uint8),
        "pic_max": np.concatenate(pmax).astype(np.uint8),
        "mean": mean.astype(np.uint8),
    }

    sx, sy = src_w / W, src_h / H
    top_px, bot_px = top * sy, bot * sy
    left_px, right_px = left * sx, right * sx
    dark = mean < 18.0

    states, n_irregular, plates = derive_states(
        top_px, bot_px, left_px, right_px,
        (band_luma["top_max"], band_luma["bot_max"],
         band_luma["left_max"], band_luma["right_max"]),
        dark, src_w, src_h, H, args.median_win)
    runs = smooth_runs(states, args.min_run)

    if args.dump_bands:
        np.savez_compressed(
            args.dump_bands, fps=np.float64(fps),
            src_w=np.int32(src_w), src_h=np.int32(src_h),
            raster=np.array([W, H], dtype=np.int32),
            top_h=top, bot_h=bot, left_h=left, right_h=right,
            rowmax=np.concatenate(prow), colmax=np.concatenate(pcol),
            **band_luma)

    emit(args, states, runs, plates, n_irregular, fps, src_w, src_h, W, H)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
