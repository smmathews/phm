#!/usr/bin/env python3
"""
phm_verify.py -- the go/no-go checks.  Run before committing to an encode.

1. Timeline identity: do the two discs have the same frame count / duration?
2. Geometry: measure the actual content rectangle of each state on each disc.
3. The big one -- is disc 2's 1.43 image a pure centre crop of disc 1's 1.78
   image?  We grab frame pairs from inside matching space runs and search for
   the (dx, dy) that maximises PSNR.  If dx=dy=0 and PSNR is high (>= ~40 dB),
   the one-source strategy is safe and you can throw disc 2 away.
   If dx/dy are non-zero, disc 2 was REFRAMED per shot and must be used as a
   source (two-source strategy), which means per-shot alignment work.

Usage:
    phm_verify.py --a disc1.mkv --b disc2.mkv --edl work/edl.json --samples 6
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np


def probe(path: str) -> dict:
    """Stream facts + container duration.  Deliberately does NOT count frames:
    these MKVs have nb_frames=N/A, and -count_frames decodes the whole 85 GB file.
    phm_bars already counted every frame during its decode, so we take the count
    from there when available."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries",
         "stream=width,height,r_frame_rate,avg_frame_rate:format=duration",
         "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    js = json.loads(out)
    st = js["streams"][0]
    try:
        st["_duration"] = float(js["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        st["_duration"] = 0.0
    return st


def grab(path: str, ts: float, w: int, h: int) -> np.ndarray:
    """One frame as uint8 gray at w x h (exact, via -frames:v 1)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{ts:.6f}", "-i", path,
           "-map", "0:v:0", "-frames:v", "1",
           "-vf", f"scale={w}:{h}:flags=area,format=gray",
           "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    out = subprocess.run(cmd, capture_output=True).stdout
    if len(out) < w * h:
        raise RuntimeError(f"frame grab failed at {ts} from {path}")
    return np.frombuffer(out[: w * h], dtype=np.uint8).reshape(h, w)


def union_bbox(path: str, timestamps: list[float], w: int, h: int) -> list[int]:
    """Union of content rectangles over several frames -- the exact image
    rectangle, to the pixel.  A single frame can under-report on a dark shot;
    the union of five cannot under-report, and over-reports only by a pixel of
    ringing, which is why we take the max extent."""
    x0 = y0 = 10 ** 9
    x1 = y1 = -1
    for t in timestamps:
        img = grab(path, t, w, h)
        x, y, bw, bh = bbox(img)
        x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x + bw), max(y1, y + bh)
    return [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]


def bbox(img: np.ndarray, thr: int = 20) -> tuple[int, int, int, int]:
    """Bounding box of non-black content: (x, y, w, h)."""
    mask = img > thr
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    if len(rows) == 0 or len(cols) == 0:
        return (0, 0, img.shape[1], img.shape[0])
    return (int(cols[0]), int(rows[0]),
            int(cols[-1] - cols[0] + 1), int(rows[-1] - rows[0] + 1))


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(np.mean((a.astype(np.float32) - b.astype(np.float32)) ** 2))
    return 99.0 if mse <= 1e-9 else 10.0 * np.log10(255.0 ** 2 / mse)


def ncc(a: np.ndarray, b: np.ndarray) -> float:
    """Normalised cross-correlation: 1.0 = same framing, immune to exposure/encode
    differences that would depress raw PSNR."""
    x = a.astype(np.float64).ravel()
    y = b.astype(np.float64).ravel()
    x -= x.mean()
    y -= y.mean()
    den = float(np.sqrt((x * x).sum() * (y * y).sum()))
    return 99.0 if den <= 1e-9 else float((x * y).sum() / den)


def best_shift(ref: np.ndarray, tgt: np.ndarray, rng: int, step: int) -> tuple[int, int, float]:
    """Coarse search for the (dx,dy) shift on ref that best matches tgt."""
    best = (0, 0, -1e9)
    for dy in range(-rng, rng + 1, step):
        for dx in range(-rng, rng + 1, step):
            cand = shift_crop(ref, dx, dy)
            s = psnr(cand, tgt)
            if s > best[2]:
                best = (dx, dy, s)
    return best


def shift_crop(img: np.ndarray, dx: int, dy: int) -> np.ndarray:
    h, w = img.shape
    out = np.zeros_like(img)
    ys0, ys1 = max(0, dy), min(h, h + dy)
    xs0, xs1 = max(0, dx), min(w, w + dx)
    out[ys0 - dy:ys1 - dy, xs0 - dx:xs1 - dx] = img[ys0:ys1, xs0:xs1]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--edl", default=None,
                    help="optional EDL; not needed if --a-bars is given")
    ap.add_argument("--a-bars", default=None,
                    help="disc1 bars.json -- lets verify find steady space/earth frames "
                         "without needing an EDL first (removes the chicken-and-egg)")
    ap.add_argument("--b-bars", default=None)
    ap.add_argument("--samples", type=int, default=6)
    ap.add_argument("--search", type=int, default=48, help="+/- px shift search")
    ap.add_argument("--work", default="work", help="analysis raster width")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    pa, pb = probe(args.a), probe(args.b)
    fps = eval_rate(pa.get("avg_frame_rate") or pa.get("r_frame_rate"))

    def frame_count(bars_path, p):
        if bars_path and Path(bars_path).exists():
            return int(json.loads(Path(bars_path).read_text())["frames"]), "phm_bars decode"
        d = float(p.get("_duration") or 0)
        return (round(d * fps), "container duration x fps") if d else (0, "unknown")

    fa, fa_src = frame_count(args.a_bars, pa)
    fb, fb_src = frame_count(args.b_bars, pb)

    report: dict = {
        "disc1": {"path": args.a, "frames": fa, "frames_from": fa_src, "fps": fps,
                  "duration_s": round(fa / fps, 3), "size": [pa["width"], pa["height"]]},
        "disc2": {"path": args.b, "frames": fb, "frames_from": fb_src, "fps": fps,
                  "duration_s": round(fb / fps, 3), "size": [pb["width"], pb["height"]]},
        "frame_delta": fa - fb,
        "checks": [],
    }
    ok = True

    report["checks"].append({
        "check": "identical timeline",
        "pass": fa == fb,
        "detail": f"disc1={fa} frames ({fa_src}), disc2={fb} frames ({fb_src}), "
                  f"delta={fa-fb:+d}",
    })
    ok &= fa == fb

    # ---- geometry of each state, measured to the pixel ---------------------
    # This is what makes "exactly like disc N" exact: the 1.43 crop is taken from
    # measurement, not from the 1.43 formula (real discs may use 3090 or 3088).
    edl_data = json.loads(Path(args.edl).read_text()) if (args.edl and Path(args.edl).exists()) else None
    if edl_data:
        segs = edl_data["segments"]
    elif args.a_bars and Path(args.a_bars).exists():
        # Derive intervals straight from the measured matte states.  This is what
        # breaks the ordering problem: bars -> verify -> edl, no throwaway EDL.
        A = json.loads(Path(args.a_bars).read_text())
        segs = []
        for r in A["runs"]:
            k = ("space" if r["state"] in ("full", "tall")
                 else "earth" if r["state"] in ("scope", "window") else None)
            if k:
                segs.append({"kind": k, "start_frame": r["start"],
                             "end_frame": r["end"], "frames": r["frames"]})
    else:
        segs = []
    geo: dict = {}
    if segs:
        for kind in ("space", "earth"):
            cand = [x for x in segs if x["kind"] == kind]
            if not cand:
                continue
            longest = max(cand, key=lambda x: x["frames"])
            a, b = longest["start_frame"], longest["end_frame"]
            ts = [((a + (b - a) * k / 5) / fps) for k in range(1, 5)]
            for tag, path in (("disc1", args.a), ("disc2", args.b)):
                geo[f"{tag}_{kind}"] = union_bbox(path, ts, 3840, 2160)
    if not geo:
        for tag, path in (("disc1", args.a), ("disc2", args.b)):
            b = bbox(grab(path, 10.0, 3840, 2160))
            geo[f"{tag}_space"] = list(b)
    for k, v in geo.items():
        geo[k] = [int(x) for x in v]
    report["geometry"] = geo
    if "disc2_space" in geo:
        sp = geo["disc2_space"]
        report["checks"].append({
            "check": "disc2 space image rectangle (exact crop numbers)",
            "pass": True,
            "detail": f"x={sp[0]} y={sp[1]} w={sp[2]} h={sp[3]}  "
                      f"(1.43 formula would give x=376 w=3088)",
        })

    # ---- centre-crop equivalence test --------------------------------------
    crops = []
    if segs:
        space = [s for s in segs if s["kind"] == "space"]
        if space:
            step = max(1, len(space) // max(1, args.samples))
            for s in space[::step][: args.samples]:
                mid = (s["start_frame"] + s["end_frame"]) / 2
                crops.append({"tc": mid / fps, "seg": s.get("id", f"f{s['start_frame']}")})
    if not crops:
        crops = [{"tc": t, "seg": None} for t in (30.0, 900.0, 1800.0, 3600.0, 5400.0, 7200.0)]

    W, H = 960, 540
    results = []
    for c in crops:
        try:
            a = grab(args.a, c["tc"], W, H)
            b = grab(args.b, c["tc"], W, H)
        except RuntimeError as e:
            results.append({"tc": c["tc"], "error": str(e)})
            continue
        if a.max() <= 20 or b.max() <= 20:
            results.append({"tc": c["tc"], "skipped": "black frame"})
            continue
        # centre-crop the 1.78 frame to 1.43 before comparing
        cw = int(round(H * 1.43))
        x0 = (W - cw) // 2
        a_c = a[:, x0:x0 + cw]
        bx, by, bw, bh = bbox(b, 20)
        b_c = b[by:by + bh, bx:bx + bw]
        # resize both to a common raster by nearest slicing
        hh = min(a_c.shape[0], b_c.shape[0])
        ww = min(a_c.shape[1], b_c.shape[1])
        a_c = a_c[:hh, :ww]
        b_c = b_c[:hh, :ww]
        dx, dy, s_best = best_shift(a_c, b_c, args.search // 4, 2)
        results.append({
            "tc": round(c["tc"], 3),
            "seg": c["seg"],
            "psnr_at_0_0": round(psnr(a_c, b_c), 2),
            "ncc_at_0_0": round(ncc(a_c, b_c), 5),
            "best_shift_px": [dx, dy],
            "psnr_at_best": round(s_best, 2),
            "crop_bbox_disc2": [int(bx), int(by), int(bw), int(bh)],
        })

    valid = [r for r in results if "psnr_at_0_0" in r]
    if valid:
        med0 = float(np.median([r["psnr_at_0_0"] for r in valid]))
        medncc = float(np.median([r["ncc_at_0_0"] for r in valid]))
        maxshift = int(np.max([abs(v) for r in valid for v in r["best_shift_px"]]))
        # 4:1 downscale hides ~2px of offset; allow the coarse step
        pure_crop = maxshift <= 2 and medncc >= 0.985
        report["checks"].append({
            "check": "disc2 1.43 is a pure centre crop of disc1 1.78",
            "pass": bool(pure_crop),
            "detail": f"median NCC = {medncc:.4f}, median PSNR = {med0:.1f} dB, "
                      f"max |shift| = {maxshift} px (raster downscaled x4)",
            "implication": "use --strategy one-source" if pure_crop
                           else "use --strategy two-source and review per-shot framing",
        })
        ok &= pure_crop
    report["crop_test"] = results

    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(json.dumps(report, indent=2))

    print("\n=== phm_verify ===")
    for chk in report["checks"]:
        print(f"[{'PASS' if chk['pass'] else 'FAIL'}] {chk['check']}")
        print(f"        {chk['detail']}")
        if chk.get("implication"):
            print(f"        -> {chk['implication']}")
    print("measured image rectangles [x, y, w, h]:")
    for k, v in geo.items():
        print(f"  {k:14s} {v}  AR {v[2]/v[3]:.4f}")
    for r in results:
        print(f"  t={r.get('tc')}s seg={r.get('seg')} ncc={r.get('ncc_at_0_0')} "
              f"psnr0={r.get('psnr_at_0_0')} shift={r.get('best_shift_px')} {r.get('error','')}")
    return 0 if ok else 1


def eval_rate(s: str) -> float:
    if not s:
        return 24000 / 1001
    if "/" in s:
        a, b = s.split("/")
        return float(a) / float(b) if float(b) else 24000 / 1001
    return float(s)


if __name__ == "__main__":
    sys.exit(main())
