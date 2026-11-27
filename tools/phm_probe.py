#!/usr/bin/env python3
"""
phm_probe.py -- sanity-check ONE rip and identify which disc it is.

Run this the moment a rip finishes, before spending 20 minutes on phm_bars.  It
answers the questions that actually go wrong at rip time:

  * is this the main feature, or a bonus playlist?        (duration + frame count)
  * is this the 1.43 disc or the 1.78 disc?               (measured matte geometry)
  * is Dolby Vision intact, and which profile?            (P7 dual-layer vs P5/P8)
  * is the Atmos track present, and are all the subs there?
  * what is the EXACT image rectangle?                    (drives the 1.43 crop)

The disc identification is the useful trick: it measures the matte instead of
trusting the filename, so a swapped d1.mkv / d2.mkv is caught immediately.

Usage
    phm_probe.py -i D:\\PHM\\d2.mkv
    phm_probe.py -i D:\\PHM\\d2.mkv --bars work\\d2.bars.json   # exact, after phm_bars
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

BLACK = 20
EXPECTED_FRAMES = 225_177          # measured on the retail D2 rip: 156:32 @ 23.976
EXPECTED_RUNTIME_MIN = 156.5
RUNTIME_TOL_MIN = 2.5


def jprobe(path: str, args: list[str]) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", *args, "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def grab_gray(path: str, ts: float, w: int, h: int) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{ts:.6f}", "-i", path,
           "-map", "0:v:0", "-frames:v", "1",
           "-vf", f"scale={w}:{h}:flags=area,format=gray",
           "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    buf = subprocess.run(cmd, capture_output=True).stdout
    if len(buf) < w * h:
        raise RuntimeError(f"frame grab failed at {ts:.3f}s")
    return np.frombuffer(buf[: w * h], dtype=np.uint8).reshape(h, w)


def bbox(img: np.ndarray, thr: int = BLACK) -> tuple[int, int, int, int]:
    m = img > thr
    rows, cols = np.where(m.any(axis=1))[0], np.where(m.any(axis=0))[0]
    if not len(rows) or not len(cols):
        return (0, 0, img.shape[1], img.shape[0])
    return (int(cols[0]), int(rows[0]),
            int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))


def union_rect(path: str, stamps: list[float], w: int, h: int) -> list[int]:
    x0 = y0 = 10 ** 9
    x1 = y1 = -1
    for t in stamps:
        x, y, bw, bh = bbox(grab_gray(path, t, w, h))
        x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x + bw), max(y1, y + bh)
    return [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]


def bars_of(img: np.ndarray) -> tuple[int, int, int, int]:
    """(top, bottom, left, right) matte thickness in pixels, measured from the
    edge inwards.  Unlike a content bounding box this is not fooled by a dark
    scene that happens to be black at the border."""
    def lead(a: np.ndarray) -> int:
        m = a > BLACK
        n = len(a)
        return int(np.where(m, np.arange(n), n).min())
    rowmax, colmax = img.max(axis=1), img.max(axis=0)
    return lead(rowmax), lead(rowmax[::-1]), lead(colmax), lead(colmax[::-1])


def classify_bars(t: int, b: int, l: int, r: int, W: int, H: int) -> str:
    """A real matte is symmetric, so symmetry is what rejects spurious 'bars'
    caused by a dark edge on a wide shot."""
    tolx, toly = max(4, int(0.012 * W)), max(4, int(0.012 * H))
    pillar = l >= 0.05 * W and r >= 0.05 * W and abs(l - r) <= tolx
    letter = t >= 0.05 * H and b >= 0.05 * H and abs(t - b) <= toly
    if pillar and letter:
        return "earth 2.39 (windowboxed inside 1.43)"
    if pillar:
        return "space 1.43 (pillarboxed, full height)"
    if letter:
        return "earth 2.39 (letterboxed, full width)"
    if max(t, b, l, r) < 0.05 * min(W, H):
        return "space 1.78 (fills frame)"
    return "indeterminate (dark edge)"


def classify(rect: list[int], W: int, H: int) -> str:
    x, y, w, h = rect
    full_w, full_h = w >= W * 0.995, h >= H * 0.995
    if full_w and full_h:
        return "space 1.78 (fills frame)"
    if full_w and not full_h:
        return "earth 2.39 (letterboxed, full width)"
    if full_h and not full_w:
        return "space 1.43 (pillarboxed, full height)"
    return "earth 2.39 (windowboxed inside 1.43)"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-i", "--input", required=True)
    ap.add_argument("--bars", default=None, help="bars.json for exact rects per state")
    ap.add_argument("--samples", type=int, default=12, help="uniform samples if no --bars")
    args = ap.parse_args()

    info = jprobe(args.input, ["-show_streams", "-show_format"])
    v = next((s for s in info["streams"] if s.get("codec_type") == "video"), None)
    if not v:
        print("ERROR: no video stream", file=sys.stderr)
        return 2
    W, H = int(v["width"]), int(v["height"])
    num, den = (v.get("avg_frame_rate") or "24000/1001").split("/")
    fps = float(num) / float(den or 1)
    dur = float(info["format"].get("duration", 0))
    nb = v.get("nb_frames")
    frames = int(nb) if nb and nb.isdigit() else round(dur * fps)

    print(f"\n=== {Path(args.input).name} ===")
    print(f"container : {info['format'].get('format_name')}  "
          f"{float(info['format'].get('size', 0))/1e9:.1f} GB")
    print(f"duration  : {dur/60:.2f} min   frames ~{frames:,} @ {fps:.4f} fps")
    print(f"video     : {v.get('codec_name')} {v.get('profile','')} "
          f"{W}x{H} {v.get('pix_fmt')}")

    # ---- Dolby Vision / HDR10 ---------------------------------------------
    sd = {d.get("side_data_type", ""): d for d in v.get("side_data_list", []) or []}
    dvi = next((d for k, d in sd.items() if "DOVI" in k.upper() or "DOLBY VISION" in k.upper()), None)
    if dvi:
        print(f"dolby vis.: profile {dvi.get('dv_profile')}  level {dvi.get('dv_level')}  "
              f"BL={dvi.get('bl_present_flag')} EL={dvi.get('el_present_flag')} "
              f"RPU={dvi.get('rpu_present_flag')}  cmpat={dvi.get('dv_bl_signal_compatibility_id')}")
        if str(dvi.get("dv_profile")) == "7":
            print("            -> P7 dual-layer; a re-encode drops the EL, so plan a "
                  "P8.1 RPU pass (or ship HDR10)")
    else:
        print("dolby vis.: NONE in the stream (MakeMKV keeps DV; another tool may have dropped it)")
    # DV discs often carry NO HDR10 SEI at all.  Frame 1 alone can mislead, so
    # sample a few points before concluding it is absent.
    md = next((d for k, d in sd.items() if "Mastering display" in k), None)
    cl = next((d for k, d in sd.items() if "Content light" in k or "Light Level" in k), None)
    if not md:
        try:
            fr = jprobe(args.input, ["-select_streams", "v:0", "-show_frames",
                                     "-read_intervals", "%+#1,%&#1", "-show_entries",
                                     "frame=side_data_list"])["frames"]
            for f in fr:
                for d in f.get("side_data_list", []) or []:
                    if "Mastering display" in d.get("side_data_type", ""):
                        md = d
                    if "Content light" in d.get("side_data_type", ""):
                        cl = d
        except Exception:  # noqa: BLE001
            pass
    if md:
        print(f"HDR10     : mastering display present"
              + (f", MaxCLL {cl.get('max_content')}/{cl.get('max_average')}" if cl else ", no MaxCLL"))
    else:
        print("HDR10     : no mastering-display SEI in the first frame")

    # ---- audio / subs ------------------------------------------------------
    aud = [s for s in info["streams"] if s.get("codec_type") == "audio"]
    print(f"audio     : {len(aud)} track(s)")
    for s in aud:
        tags = s.get("tags", {})
        atmos = ""
        if s.get("codec_name") == "truehd":
            atmos = "  [Atmos]" if (s.get("channels", 0) and
                                    any("atmos" in str(t).lower() for t in tags.values())) \
                or s.get("profile") else "  [TrueHD]"
        print(f"            {s.get('index'):>3} {s.get('codec_name')}/{s.get('profile','')} "
              f"ch={s.get('channels')} {tags.get('language','?')} {tags.get('title','')}{atmos}")
    subs = [s for s in info["streams"] if s.get("codec_type") == "subtitle"]
    print(f"subtitles : {len(subs)} track(s)  "
          + ", ".join(s.get("tags", {}).get("language", "?") for s in subs))

    # ---- geometry: identify the disc --------------------------------------
    rects: dict[str, list[int]] = {}
    if args.bars and Path(args.bars).exists():
        A = json.loads(Path(args.bars).read_text())
        want = {"space": ("full", "tall"), "earth": ("scope", "window")}
        for kind, states in want.items():
            runs = [r for r in A["runs"] if r["state"] in states]
            if not runs:
                continue
            longest = max(runs, key=lambda r: r["frames"])
            stamps = [((longest["start"] + (longest["end"] - longest["start"]) * k / 4) / fps)
                      for k in range(1, 4)]
            r = union_rect(args.input, stamps, W, H)
            rects[classify(r, W, H)] = r
    else:
        step = dur / (args.samples + 1)
        bucket: dict[str, list[list[int]]] = {}
        for k in range(1, args.samples + 1):
            img = grab_gray(args.input, k * step, W, H)
            t, b_, l, r_ = bars_of(img)
            label = classify_bars(t, b_, l, r_, W, H)
            bucket.setdefault(label, []).append([l, t, W - l - r_, H - t - b_])
        for label, rs in bucket.items():
            rects[label] = [min(x[0] for x in rs), min(x[1] for x in rs),
                            max(x[2] for x in rs), max(x[3] for x in rs)]

    print("geometry  :")
    for label, rect in rects.items():
        x, y, w, h = rect
        print(f"            {label:42s} x={x:<5} y={y:<5} w={w:<5} h={h:<5} AR {w/h:.3f}")

    kinds = " ".join(k for k in rects if not k.startswith("indeterminate"))
    is_143 = ("1.43" in kinds) or ("windowboxed" in kinds)
    is_178 = ("1.78" in kinds) or ("letterboxed" in kinds)
    print("\nverdict   :", end=" ")
    if is_143 and not is_178:
        print("this is the 1.43 disc (D2) -- space is pillarboxed, earth is windowboxed")
    elif is_178 and not is_143:
        print("this is the 1.78 disc (D1) -- space fills the frame, earth is letterboxed")
    elif is_143 and is_178:
        print("MIXED/ambiguous -- inspect before proceeding")
    else:
        print("could not classify")

    flagged = False
    if abs(dur / 60 - EXPECTED_RUNTIME_MIN) > RUNTIME_TOL_MIN:
        print(f"          : WARNING runtime {dur/60:.1f} min, expected ~{EXPECTED_RUNTIME_MIN}")
        flagged = True
    if abs(frames - EXPECTED_FRAMES) > 60:
        print(f"          : WARNING ~{frames:,} frames, expected ~{EXPECTED_FRAMES:,}")
        flagged = True
    if not aud:
        print("          : WARNING no audio track")
        flagged = True
    if "disc2_space" not in rects and "space 1.43" in kinds:
        sp = next((v for k, v in rects.items() if "1.43" in k), None)
        if sp:
            print(f"          : expected 1.43 crop x~376 w~3088 -> measured x={sp[0]} w={sp[2]}"
                  f"  (phm_edl snaps the bar to even)")
    return 0 if not flagged else 1


if __name__ == "__main__":
    sys.exit(main())
