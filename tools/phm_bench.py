#!/usr/bin/env python3
"""
phm_bench.py -- encoder bake-off on the actual film, before committing 156 minutes.

The question NVENC has to answer on this title is not "is it fast" but "does it
hold up in the dark".  Project Hail Mary is ~76% space: near-black gradients,
stars, grain.  That is precisely where a fast encoder bands first, so a generic
benchmark on bright demo material tells you nothing.

For each clip it encodes with both encoders through the SAME filter chain the real
render uses, times them, and scores the result against the source with VMAF
(falling back to PSNR if libvmaf is missing).  Then it extrapolates to the whole
film.

Usage
    # automatic clip choice from the EDL (longest space, longest earth, a transition)
    phm_bench.py --mkv d1.mkv --edl work/edl.json --out work/bench

    # explicit clips: start_frame:frames
    phm_bench.py --mkv d1.mkv --clips 12000:240 80000:240 --out work/bench

    # compare NVENC CQ levels
    phm_bench.py --mkv d1.mkv --edl work/edl.json --nvenc-cq 16,18,20
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_MD = "G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,1)"


def x265_params(md: str, cl: str) -> str:
    return ("log-level=error:repeat-headers=1:info=0:range=limited:"
            "colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:"
            f"master-display={md}:max-cll={cl}:hdr10=1")


def chain(action: str, crop: dict, cw: int, ch: int, out_fmt: str) -> str:
    if action == "crop143":
        vf = (f"crop={crop['w']}:{crop['h']}:{crop['x']}:{crop['y']},"
              f"pad={cw}:{ch}:{crop['x']}:{crop['y']}:black")
    else:
        vf = "null"
    return vf + f",format={out_fmt}"


def pick_clips(edl: dict, n: int = 3) -> list[dict]:
    segs = edl["segments"]
    picks: list[dict] = []
    for kind in ("space", "earth", "transition"):
        cand = [s for s in segs if s["kind"] == kind and s["frames"] >= 96]
        if cand:
            best = max(cand, key=lambda s: s["frames"])
            picks.append({"label": kind, "action": best["action"],
                          "start": best["start_frame"],
                          "frames": min(240, best["frames"])})
    while len(picks) < n and picks:
        picks.append(dict(picks[0], label=picks[0]["label"] + "+"))
    return picks


def have_libvmaf() -> bool:
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"],
                             capture_output=True, text=True).stdout
        return "libvmaf" in out
    except Exception:  # noqa: BLE001
        return False


MODE = {"constqp": True, "multipass": False}


def encode(src: str, dst: Path, start: float, frames: int, vf: str,
           encoder: str, level: int, preset: str, md: str, cl: str) -> dict:
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", f"{start:.6f}", "-i", src,
           "-map", "0:v:0", "-an", "-sn", "-dn", "-frames:v", str(frames), "-vf", vf]
    if encoder == "nvenc":
        cmd += ["-c:v", "hevc_nvenc", "-preset", preset, "-tune", "hq",
                "-profile:v", "main10", "-pix_fmt", "p010le"]
        if MODE["constqp"]:
            cmd += ["-rc", "constqp", "-qp", str(level)]
        else:
            cmd += ["-rc", "vbr", "-cq", str(level), "-b:v", "0"]
        cmd += ["-spatial-aq", "1", "-aq-strength", "8", "-temporal-aq", "1",
                "-rc-lookahead", "32", "-bf", "3", "-b_ref_mode", "2", "-g", "240"]
        if MODE["multipass"]:
            cmd += ["-multipass", "fullres"]
    else:
        cmd += ["-c:v", "libx265", "-preset", preset, "-crf", str(level),
                "-pix_fmt", "yuv420p10le", "-x265-params", x265_params(md, cl)]
    cmd += ["-color_primaries", "bt2020", "-color_trc", "smpte2084",
            "-colorspace", "bt2020nc", "-color_range", "tv", "-f", "matroska", str(dst)]

    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True)
    el = time.time() - t0
    if p.returncode != 0:
        # the informative line comes first; the tail is just cascading fallout
        cause = ("cannot load", "no capable", "no nvenc", "opencodesession",
                 "cuda_error", "initializeencoder", "unsupported device",
                 "not supported", "driver")
        lines = [ln.strip() for ln in p.stderr.splitlines() if ln.strip()]
        pick = next((ln for ln in lines if any(k in ln.lower() for k in cause)),
                    lines[-1] if lines else "encode failed")
        return {"error": pick}
    size = dst.stat().st_size
    return {"seconds": el, "fps": frames / el if el else 0,
            "bytes": size, "mbps": size * 8 / (frames / 24) / 1e6}


def score(enc: Path, src: str, start: float, frames: int, ref_chain: str,
          use_vmaf: bool) -> dict:
    """Compare the encode against the source put through the same filter chain."""
    # bare filename: a drive-letter colon inside a filter option terminates it,
    # which silently broke every VMAF measurement on Windows
    log = Path("vmaf_tmp.json")
    filt = (f"[1:v]setpts=PTS-STARTPTS,{ref_chain},format=yuv420p[ref];"
            f"[0:v]setpts=PTS-STARTPTS,format=yuv420p[dis];")
    if use_vmaf:
        filt += (f"[dis][ref]libvmaf=n_threads=8:log_fmt=json:"
                 f"log_path={log.name}")
    else:
        filt += "[dis][ref]psnr"
    cmd = ["ffmpeg", "-v", "info", "-nostdin", "-i", str(enc), "-ss", f"{start:.6f}",
           "-i", src, "-t", f"{frames/24:.6f}", "-filter_complex", filt, "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    m = re.search(r"VMAF score:\s*([0-9.]+)", p.stderr)
    if use_vmaf and m:
        return {"vmaf": float(m.group(1))}
    if use_vmaf and log.exists():
        try:
            data = json.loads(log.read_text())
            return {"vmaf": float(data["pooled_metrics"]["vmaf"]["mean"])}
        except Exception:  # noqa: BLE001
            pass
    m = re.search(r"average:(?P<psnr>[0-9.]+)", p.stderr)
    return {"psnr": float(m.group("psnr"))} if m else {"score": "n/a"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mkv", required=True, help="source disc 1 mkv")
    ap.add_argument("--edl", default=None)
    ap.add_argument("--clips", nargs="*", default=None, help="start_frame:frames ...")
    ap.add_argument("--out", default="work/bench")
    ap.add_argument("--canvas", default="3840x2160")
    ap.add_argument("--crop", default=None, help="1.43 crop WxH+X+Y (default from EDL)")
    ap.add_argument("--x265-crf", default="16,18")
    ap.add_argument("--nvenc-cq", default="16,18,20")
    ap.add_argument("--x265-preset", default="slow")
    ap.add_argument("--nvenc-preset", default="p7")
    ap.add_argument("--nvenc-mode", choices=["constqp", "vbr"], default="constqp",
                    help="constqp is verified working on this build; cq/vbr produced "
                         "byte-identical output at every level")
    ap.add_argument("--nvenc-multipass", action="store_true", help="costs ~1.7x speed")
    ap.add_argument("--total-frames", type=int, default=224415)
    ap.add_argument("--fps", type=float, default=24000 / 1001)
    args = ap.parse_args()
    MODE["constqp"] = args.nvenc_mode == "constqp"
    MODE["multipass"] = args.nvenc_multipass

    cw, ch = (int(v) for v in args.canvas.split("x"))
    if args.crop:
        w, h, x, y = re.split(r"[x+]", args.crop)
        crop = {"w": int(w), "h": int(h), "x": int(x), "y": int(y)}
    elif args.edl:
        crop = json.loads(Path(args.edl).read_text())["geometry"]["crop143"]
    else:
        crop = {"w": 2 * round(ch * 1.43 / 2), "h": ch,
                "x": (cw - 2 * round(ch * 1.43 / 2)) // 2, "y": 0}

    if args.edl:
        clips = pick_clips(json.loads(Path(args.edl).read_text()))
    elif args.clips:
        clips = []
        for c in args.clips:
            s, n = c.split(":")
            clips.append({"label": f"f{s}", "action": "passthrough",
                          "start": int(s), "frames": int(n)})
    else:
        print("need --edl or --clips", file=sys.stderr)
        return 2

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    use_vmaf = have_libvmaf()
    print(f"scoring with {'VMAF' if use_vmaf else 'PSNR (libvmaf unavailable)'}")
    print(f"clips: " + ", ".join(f"{c['label']}@f{c['start']}+{c['frames']}" for c in clips))

    rows = []
    for c in clips:
        print(f"\n== {c['label']}  frame {c['start']}  {c['frames']} frames "
              f"({c['frames']/args.fps:.1f}s)  action={c['action']}")
        start = c["start"] / args.fps
        ref_chain = chain(c["action"], crop, cw, ch, "yuv420p10le")

        for enc, levels, preset, fmt in (
                ("x265", [int(v) for v in args.x265_crf.split(",")], args.x265_preset, "yuv420p10le"),
                ("nvenc", [int(v) for v in args.nvenc_cq.split(",")], args.nvenc_preset, "p010le")):
            for lvl in levels:
                tag = f"{c['label']}_f{c['start']}_{enc}{lvl}"
                dst = out / f"{tag}.mkv"
                r = encode(args.mkv, dst, start, c["frames"],
                           chain(c["action"], crop, cw, ch, fmt),
                           enc, lvl, preset, DEFAULT_MD, "1000,400")
                if "error" in r:
                    print(f"  {enc:5s} {lvl:<3} FAILED: {r['error'][:100]}")
                    continue
                s = score(dst, args.mkv, start, c["frames"], ref_chain, use_vmaf)
                rows.append({"clip": c["label"], "encoder": enc, "level": lvl, **r, **s, "file": dst.name})
                metric = (f"VMAF {s['vmaf']:.2f}" if "vmaf" in s
                          else f"PSNR {s['psnr']:.2f} dB" if "psnr" in s else "score n/a")
                print(f"  {enc:5s} {lvl:<3} {r['fps']:6.1f} fps  {r['mbps']:6.1f} Mbps  "
                      f"{r['bytes']/1e6:7.1f} MB  {metric}")

    if not rows:
        print("\nno successful encodes", file=sys.stderr)
        return 1

    print(f"\n=== extrapolated to the full film ({args.total_frames} frames) ===")
    print(f"{'clip':12s} {'enc':6s} {'lvl':>4s} {'fps':>7s} {'Mbps':>7s} "
          f"{'file':>9s} {'encode':>8s}  score")
    seen = set()
    for r in rows:
        est_s = args.total_frames / r["fps"] if r["fps"] else 0
        est_gb = r["mbps"] * (args.total_frames / args.fps) / 8 / 1e3
        metric = (f"VMAF {r['vmaf']:.2f}" if "vmaf" in r else
                  f"PSNR {r['psnr']:.1f}" if "psnr" in r else "-")
        print(f"{r['clip']:12s} {r['encoder']:6s} {r['level']:>4} {r['fps']:7.1f} "
              f"{r['mbps']:7.1f} {est_gb:8.1f}G {est_s/3600:7.1f}h  {metric}")
        seen.add((r["encoder"], r["level"]))

    (out / "results.json").write_text(json.dumps(rows, indent=2))
    print(f"\nresults: {out/'results.json'}")
    print("dark-gradient check: open the space clips' encodes and look for banding in the "
          "black. VMAF is weak exactly there, so eyes win.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
