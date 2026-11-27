#!/usr/bin/env python3
"""
phm_sdr_check.py -- QC the 1080p SDR sidecar against the Blu-ray and the EDL.

Checks that matter for this file:

  * container/video tags: 1920x1080 H.264 High 8-bit yuv420p, BT.709, no DV/HDR
  * duration and (optionally) frame count against the EDL
  * Earth samples: sidecar vs the Blu-ray at the same timeline frame (PSNR)
  * space samples: sidecar vs a fresh libplacebo tone map of D2 (PSNR)
  * geometry: the 1.43 space is centred with true-black side bars; the 2.39
    Earth is full width with black top/bottom bars
  * audio/subtitle/chapter presence

Usage
    python tools/phm_sdr_check.py --out D:\\PHM\\out\\PHM-hybrid-DV-v2-1080p-SDR.mkv \
        --bd D:\\PHM\\bd.mkv --disc2 D:\\PHM\\d2.mkv --edl work\\edl.new.json
    # add --count for the exact 225,177-frame check (decodes the whole file)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phm_sdr import (CROP_143, SDR_TAGS, find_exe, jprobe,  # noqa: E402
                     space_filter, video_info)

W, H = 1920, 1080
ACTIVE_W = CROP_143["w"] // 2
PAD_X = (W - ACTIVE_W) // 2


def raw_y(ffmpeg: str, src: str, t: float, vf: str | None = None,
          hw: bool = False) -> np.ndarray:
    """Grab the Y plane of one frame.

    Sample at a segment start (+1 frame): every source is at an IDR/keyframe
    there, so a plain `-ss` seek is clean and fast.  Mid-GOP seeking an open-GOP
    Blu-ray can leave the first frame without its references.
    """
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-ss", f"{t:.6f}", "-i", src,
           "-map", "0:v:0", "-frames:v", "1"]
    if hw:
        cmd += ["-init_hw_device", "vulkan"]
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0 or len(p.stdout) < W * H:
        raise RuntimeError(f"frame grab failed at {t:.3f}s from {src}: "
                           f"{p.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(p.stdout[:W * H], dtype=np.uint8).reshape(H, W)


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(np.mean((a.astype(np.float32) - b.astype(np.float32)) ** 2))
    return 99.0 if mse == 0 else 10.0 * np.log10(255.0 ** 2 / mse)


def bar_means(y: np.ndarray) -> dict:
    return {
        "left": float(y[:, :PAD_X].mean()),
        "right": float(y[:, W - PAD_X:].mean()),
        "top": float(y[:100, :].mean()),
        "bottom": float(y[H - 100:, :].mean()),
        "active": float(y[:, PAD_X:W - PAD_X].mean()),
    }


def pick(edl: dict, source: str, n: int = 3) -> list[dict]:
    cand = [s for s in edl["segments"]
            if s["source"] == source and int(s["frames"]) >= 500]
    if not cand:
        cand = [s for s in edl["segments"] if s["source"] == source]
    cand.sort(key=lambda s: int(s["start_frame"]))
    if len(cand) <= n:
        return cand
    idx = np.linspace(0, len(cand) - 1, n).round().astype(int)
    return [cand[i] for i in idx]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bd", required=True)
    ap.add_argument("--disc2", required=True)
    ap.add_argument("--edl", required=True)
    ap.add_argument("--tonemap", default="bt.2446a")
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--ffprobe", default=None)
    ap.add_argument("--count", action="store_true",
                    help="count every frame (decodes the whole file; slow)")
    args = ap.parse_args()

    ffmpeg = find_exe("ffmpeg", args.ffmpeg,
                      [r"D:\PHM\tools\ffmpeg-full\bin\ffmpeg.exe"])
    ffprobe = find_exe("ffprobe", args.ffprobe,
                       [r"D:\PHM\tools\ffmpeg-full\bin\ffprobe.exe"])
    edl = json.loads(Path(args.edl).read_text(encoding="utf-8"))
    fps = float(edl["fps"])
    total = int(edl["frames"])

    problems: list[str] = []
    info = video_info(ffprobe, args.out)
    st = info["stream"]
    print(f"file      : {args.out}")
    print(f"video     : {st.get('codec_name')} {st.get('profile')} "
          f"{info['width']}x{info['height']} {st.get('pix_fmt')} "
          f"{st.get('color_primaries')}/{st.get('color_transfer')}/"
          f"{st.get('color_space')}/{st.get('color_range')}")
    print(f"duration  : {info['duration']:.3f}s (EDL {total/fps:.3f}s)")

    if (info["width"], info["height"]) != (W, H):
        problems.append("resolution is not 1920x1080")
    if st.get("codec_name") != "h264" or st.get("pix_fmt") != "yuv420p":
        problems.append("not H.264 8-bit 4:2:0")
    for k, want in (("color_primaries", "bt709"), ("color_transfer", "bt709"),
                    ("color_space", "bt709"), ("color_range", "tv")):
        if st.get(k) != want:
            problems.append(f"{k}={st.get(k)!r}, want {want!r}")
    if abs(info["duration"] - total / fps) > 0.2:
        problems.append("duration does not match the EDL")

    streams = jprobe(ffprobe, args.out, ["-show_streams"])["streams"]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    subs = [s for s in streams if s.get("codec_type") == "subtitle"]
    if not audio:
        problems.append("no audio")
    else:
        default = [s for s in audio if s.get("disposition", {}).get("default")]
        print(f"audio     : {len(audio)} track(s), "
              f"default={default[0].get('codec_name') if default else 'none'} "
              f"{default[0].get('channels') if default else ''}ch")
        if not default or default[0].get("codec_name") != "ac3":
            problems.append("default audio is not AC3")
    print(f"subtitles : {len(subs)} track(s)")
    chapters = jprobe(ffprobe, args.out, ["-show_chapters"]).get("chapters", [])
    print(f"chapters  : {len(chapters)}")

    # DV configuration record is container side data; reject it
    blob = json.dumps(jprobe(ffprobe, args.out, ["-show_streams"]))
    if "DOVI configuration record" in blob or '"dv_profile"' in blob:
        problems.append("Dolby Vision configuration record still present")

    if args.count:
        p = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0",
                            "-count_frames", "-show_entries",
                            "stream=nb_read_frames", "-of", "csv=p=0", args.out],
                           capture_output=True, text=True)
        n = int(p.stdout.strip() or -1)
        print(f"frames    : {n:,} (EDL {total:,})")
        if n != total:
            problems.append(f"frame count {n} != {total}")

    # ------------------------------------------------------------- samples
    ref_args = SimpleNamespace(tonemap=args.tonemap, deband=False)
    space_vf = space_filter(ref_args, W, H, ACTIVE_W, PAD_X)
    print("\nEarth samples (sidecar vs Blu-ray):")
    for s in pick(edl, "disc1"):
        t = (int(s["start_frame"]) + 1) / fps
        a = raw_y(ffmpeg, args.out, t)
        b = raw_y(ffmpeg, args.bd, t)
        p = psnr(a, b)
        print(f"  {t/60:7.2f} min  PSNR {p:5.2f} dB")
        if p < 35:
            problems.append(f"Earth PSNR {p:.1f} at {t:.1f}s")
    print("\nSpace samples (sidecar vs a fresh D2 tone map):")
    for s in pick(edl, "disc2"):
        t = (int(s["start_frame"]) + 1) / fps
        a = raw_y(ffmpeg, args.out, t)
        b = raw_y(ffmpeg, args.disc2, t, vf=space_vf, hw=True)
        p = psnr(a, b)
        bars = bar_means(b)
        print(f"  {t/60:7.2f} min  PSNR {p:5.2f} dB  "
              f"side bars L/R {bars['left']:.1f}/{bars['right']:.1f}")
        if p < 35:
            problems.append(f"space PSNR {p:.1f} at {t:.1f}s")
        if bars["left"] > 1.0 or bars["right"] > 1.0:
            problems.append(f"space side bars not black at {t:.1f}s")
    print("\nEarth framing (informational; the Blu-ray is the reference):")
    for s in pick(edl, "disc1", n=1):
        # The first frame of an Earth segment can still be a matte transition.
        # +240 is 10 s in, stable 2.39, and an NVENC keyframe (g=240).
        off = min(240, max(0, int(s["frames"]) - 1))
        t = (int(s["start_frame"]) + off) / fps
        y = raw_y(ffmpeg, args.out, t)
        bars = bar_means(y)
        print(f"  {t/60:7.2f} min  top/bottom {bars['top']:.1f}/{bars['bottom']:.1f}  "
              f"left/right {bars['left']:.1f}/{bars['right']:.1f}")
        # Some Earth shots in this film are full-frame 1.78 rather than 2.39,
        # so do not treat a non-black top/bottom as a failure.  The Earth PSNR
        # against the Blu-ray above is what proves the framing/source.  The
        # hard geometry invariant is the 1.43 side bars in space.

    print()
    if problems:
        print("FAIL:")
        for p in problems:
            print("  -", p)
        return 2
    print("PASS: 1080p SDR, BT.709, BD-matched Earth, DV-tone-mapped 1.43 space")
    return 0


if __name__ == "__main__":
    sys.exit(main())
