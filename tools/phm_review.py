#!/usr/bin/env python3
"""
phm_review.py -- build the human-review package for every ratio boundary.

Philosophy: the automatable part stops here.  Deciding where a matte-leak
transition *begins and ends* is an editorial judgement about what the eye
notices, so this tool does not decide -- it presents evidence and writes a
pre-filled overrides sheet you edit.

For each space<->earth boundary it produces:
  work/review/bnd_003_01234.png   a 3x3 contact sheet from -3s to +3s
  work/review/bnd_003_01234.txt   a frame-by-frame trace:
                                     disc1 matte height (px), disc1 band luma,
                                     disc2 matte height, disc2 band luma
                                  "LEAK" rows are frames where the matte band is
                                  neither pure black nor picture-level -- i.e.
                                  where the image is bleeding into the bars.
  work/review/overrides.draft.csv one row per boundary, pre-filled with the
                                  LEAK extent, for you to widen/narrow/delete.

Then edit overrides.draft.csv -> overrides.csv and feed it to phm_edl.py:
    kind=transition  -> always sourced from disc 1, uncropped (bleed preserved)
    kind=space      -> 1.43 treatment
    kind=earth      -> 2.39 full-width

Usage:
    phm_review.py --a work/disc1.bars.json --b work/disc2.bars.json \
                  --a-bands work/disc1.bands.npz --b-bands work/disc2.bands.npz \
                  --a-mkv disc1.mkv --b-mkv disc2.mkv --out work/review
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
from pathlib import Path

import numpy as np

BLACK = 20        # <= this in the outer band = real matte
LEAK_FRAC = 0.55  # band <= 55% of picture peak, but > BLACK = bleed
PIC_FLOOR = 40    # ignore frames whose picture is itself nearly black


def tc(frame: int, fps: float) -> str:
    s = frame / fps
    h, m = int(s // 3600), int((s % 3600) // 60)
    sec = s % 60
    return f"{h:02d}:{m:02d}:{int(sec):02d}.{int(round((sec - int(sec)) * 1000)):03d}"


def boundaries(bars: dict) -> list[int]:
    """Frame indices where the *space/earth* interpretation flips."""
    space = {"full", "tall"}
    out = []
    prev = None
    for r in bars["runs"]:
        k = "space" if r["state"] in space else "earth"
        if prev is not None and k != prev and r["state"] != "black":
            out.append(r["start"])
        if r["state"] != "black":
            prev = k
    return out


def lead(arr: np.ndarray, thr: np.ndarray) -> np.ndarray:
    """Per-row leading count of values <= thr[i] (thr varies per frame)."""
    m = arr <= thr[:, None]
    L = arr.shape[1]
    return np.where(~m, np.arange(L)[None, :], L).min(axis=1)


def matte_trace(bands: dict) -> tuple[np.ndarray, np.ndarray]:
    """Matte height (px, top+bottom) and band luma, measured with a per-frame
    threshold so the trace survives a leak: the matte is dim, not black, so a
    fixed BLACK threshold would report height 0 for every leaky frame."""
    rowmax = bands["rowmax"].astype(np.int16)
    H = rowmax.shape[1]
    pic = rowmax[:, H // 4: 3 * H // 4].max(axis=1)
    thr = np.maximum(BLACK, (LEAK_FRAC * pic).astype(np.int16))
    top = lead(rowmax, thr)
    bot = lead(rowmax[:, ::-1], thr)
    sy = float(bands["src_h"]) / float(H)
    return (top + bot) * sy, np.maximum(bands["top_max"], bands["bot_max"]).astype(int)


def transitional_mask(is_leak: np.ndarray, matte: np.ndarray, steady: float) -> np.ndarray:
    """A frame is 'in transition' if the matte is at an intermediate height
    (the animation itself) OR the matte band is leaking (dim, not black)."""
    m = (matte > 0.06 * steady) & (matte < 0.94 * steady) if steady > 0 else np.zeros_like(is_leak)
    return is_leak | m


def longest_leak_run(is_leak: np.ndarray, centre: int, window: int, max_gap: int = 3) -> tuple[int, int]:
    lo = max(0, centre - window)
    hi = min(len(is_leak), centre + window)
    # walk out from the centre, tolerating short gaps
    start = centre
    gap = 0
    for i in range(centre, lo - 1, -1):
        if is_leak[i]:
            start, gap = i, 0
        else:
            gap += 1
            if gap > max_gap:
                break
    end = centre
    gap = 0
    for i in range(centre, hi):
        if is_leak[i]:
            end, gap = i, 0
        else:
            gap += 1
            if gap > max_gap:
                break
    return start, end


def contact_sheet(mkv: str, centre_frame: int, fps: float, out_png: Path,
                  span_s: float = 1.5, cols: int = 3) -> bool:
    start = max(0.0, centre_frame / fps - span_s)
    dur = span_s * 2
    total = cols * cols
    step = max(1, int(round(dur * fps / total)))
    vf = (f"select='not(mod(n\\,{step}))',scale=480:-2,"
          f"drawtext=text='%{{pts\\:hms}}':fontsize=18:fontcolor=yellow:"
          f"box=1:boxcolor=black@0.6:x=6:y=6,tile={cols}x{cols}")
    # -copyts keeps the ORIGINAL timestamps through the seek, so the burned-in
    # label shows the real film timecode instead of restarting at 0
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-copyts",
           "-ss", f"{start:.3f}", "-i", mkv, "-to", f"{start + dur:.3f}",
           "-vf", vf, "-frames:v", "1", "-fps_mode", "passthrough",
           "-update", "1", str(out_png)]
    return subprocess.run(cmd, capture_output=True).returncode == 0 and out_png.exists()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", required=True, help="bars json, disc 1")
    ap.add_argument("--b", required=True, help="bars json, disc 2")
    ap.add_argument("--a-bands", required=True, help="bands npz, disc 1")
    ap.add_argument("--b-bands", required=True, help="bands npz, disc 2")
    ap.add_argument("--a-mkv", required=True, help="disc 1 mkv (for the contact sheets)")
    ap.add_argument("--b-mkv", default=None, help="disc 2 mkv (optional 2nd sheet)")
    ap.add_argument("--out", default="work/review")
    ap.add_argument("--window-s", type=float, default=3.0, help="search window each side")
    ap.add_argument("--sheets", action="store_true", help="also render contact-sheet PNGs (slow)")
    args = ap.parse_args()

    A = json.loads(Path(args.a).read_text())
    B = json.loads(Path(args.b).read_text())
    fps = A["fps"]
    ba = dict(np.load(args.a_bands))
    bb = dict(np.load(args.b_bands))
    ha, luma_a = matte_trace(ba)
    hb, luma_b = matte_trace(bb)
    # a leak frame = the matte band is dim but not black
    la = (luma_a > BLACK) & (luma_a <= LEAK_FRAC * ba["pic_max"].astype(int) + 1) & (ba["pic_max"] > PIC_FLOOR)
    lb = (luma_b > BLACK) & (luma_b <= LEAK_FRAC * bb["pic_max"].astype(int) + 1) & (bb["pic_max"] > PIC_FLOOR)

    def steady_letterbox(bars: dict, bands: dict) -> float:
        h, _ = matte_trace(bands)
        idx = []
        for r in bars["runs"]:
            if r["state"] in ("scope", "window"):
                idx.extend(range(r["start"], r["end"] + 1))
        return float(np.median(h[idx])) if idx else 0.0

    L1 = steady_letterbox(A, ba)
    L2 = steady_letterbox(B, bb)
    ta = transitional_mask(la, ha, L1)
    tb = transitional_mask(lb, hb, L2)

    bnds = boundaries(A)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    index_lines = ["# Boundary review", ""]
    for n, f in enumerate(bnds):
        win = int(args.window_s * fps)
        s1, e1 = longest_leak_run(ta, f, win)
        s2, e2 = longest_leak_run(tb, f, win)
        # the editorial window: union of what both discs say is "not steady"
        lo, hi = min(s1, s2), max(e1, e2)
        if hi - lo < 3:
            lo, hi = f - 2, f + 2      # no bleed found -> treat as a hard cut

        txt = out / f"bnd_{n:03d}_f{f}.txt"
        lines = [
            f"boundary #{n}  frame {f}  {tc(f, fps)}",
            f"proposed transition window: frames {lo}..{hi}  "
            f"({tc(lo, fps)} .. {tc(hi, fps)}, {(hi-lo+1)/fps:.2f}s)",
            "",
            f"{'frame':>7} {'tc':>10} {'d1_matte':>9} {'d1_luma':>8} {'d2_matte':>9} "
            f"{'d2_luma':>8}  flags",
        ]
        for i in range(max(0, lo - 12), min(len(la), hi + 13)):
            flags = []
            if la[i]:
                flags.append("LEAK1")
            if lb[i]:
                flags.append("LEAK2")
            if ta[i] and not la[i]:
                flags.append("RAMP1")
            if lo <= i <= hi:
                flags.append("<<WINDOW")
            lines.append(
                f"{i:>7} {tc(i, fps):>10} {ha[i]:>9.0f} {luma_a[i]:>8d} "
                f"{hb[i]:>9.0f} {luma_b[i]:>8d}  {' '.join(flags)}")
        txt.write_text("\n".join(lines) + "\n")

        png = out / f"bnd_{n:03d}_f{f}.png"
        sheet = ""
        if args.sheets:
            if contact_sheet(args.a_mkv, f, fps, png):
                sheet = png.name
        rows.append({"start_frame": lo, "end_frame": hi, "kind": "transition",
                     "note": f"bleed window @f{f}; review {txt.name}"})
        index_lines.append(
            f"- **#{n}** frame {f} ({tc(f, fps)}) -> frames {lo}..{hi} "
            f"({(hi-lo+1)/fps:.2f}s)  \n"
            f"  trace: `{txt.name}`" + (f"  sheet: `{sheet}`" if sheet else ""))

    draft = out / "overrides.draft.csv"
    with open(draft, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["start_frame", "end_frame", "kind", "note"])
        w.writeheader()
        w.writerows(rows)

    (out / "README.md").write_text("\n".join(index_lines) + "\n")
    print(f"{len(bnds)} boundaries -> {out}")
    print(f"  draft overrides: {draft}")
    print("  edit that file (widen/narrow/delete rows), save as overrides.csv, "
          "then pass it to phm_edl.py --overrides")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
