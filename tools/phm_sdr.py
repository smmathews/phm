#!/usr/bin/env python3
"""
phm_sdr.py -- build the 1080p SDR H.264 sidecar for the max-image hybrid edit.

The sidecar is assembled from the two best SDR sources, not by blindly tone
mapping the 4K master:

  * disc 1 / Earth (2.39, ~25% of the film): use the **Blu-ray** frames.
    They are already 1080p SDR, frame-aligned with the UHD discs, and their
    grade is the reference we are trying to match.  Nothing beats the actual
    SDR master for SDR.
  * disc 2 / space (1.43, ~75% of the film): there is no 1.43 SDR master, so
    tone map D2's HDR with libplacebo, using the Dolby Vision RPU.  The RPU's
    L1 metadata drives a per-shot tone map.  libplacebo does not apply the
    Dolby Vision L2 100-nit trims (the creative SDR trim pass), so the space
    grade will be close to, but not identical to, the Blu-ray's space grade.
    That is the honest limit of the open-source chain; the alternative is
    Dolby's cm_offline, which is not freely available.

The result is a single 1920x1080 H.264 High profile, 8-bit, BT.709 SDR file
with the Blu-ray's English PGS subtitles and the hybrid's AC3 5.1 audio.  It
direct-plays on essentially everything Plex can run.

One render = one x264 pass per EDL segment, then a lossless concat and a
stream-copy mux.  Resumable: re-run the same command after an interruption.

Usage
    # plan only (prints every ffmpeg command)
    python tools/phm_sdr.py --edl work/edl.new.json \
        --bd D:\\PHM\\bd.mkv --disc2 D:\\PHM\\d2.mkv \
        --donor D:\\PHM\\out\\PHM-hybrid-DV-v2.mkv \
        --out D:\\PHM\\out\\PHM-hybrid-DV-v2-1080p-SDR.mkv

    # render
    python tools/phm_sdr.py ... --run

    # 4-minute smoke test: first 240 frames of segments 0 and 1
    python tools/phm_sdr.py ... --start-seg 0 --end-seg 1 --max-frames 240 --run

    # fast, larger, lower-quality alternative
    python tools/phm_sdr.py ... --encoder nvenc --run

Notes
  * libplacebo + Vulkan are required for the space segments.  Gyan's
    "release essentials" Windows build does NOT include libplacebo; use the
    "release full" build (D:\\PHM\\tools\\ffmpeg-full\\bin\\ffmpeg.exe).
  * The default encoder is h264_nvenc (Turing/Ampere+); the RTX box is much
    faster at NVENC than at x264.  Use --encoder x264 if you want the last bit
    of dark-gradient quality; --qp controls NVENC (18 = high quality).
  * --tone-map bt.2446a is the default because it measured closest to the
    Blu-ray on a 34-frame sample.  bt.2390, spline, hable, mobius and
    st2094-40 are also available.
  * The 1.43 crop is 3088x2160+376+0 (measured from the discs).  The SDR
    canvas is 1920x1080, so the 1.43 image is 1544x1080 and is centred with
    188 px of black on each side.  Cropping before the tone map keeps those
    bars truly black; a global curve after the tone map would lift them.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

# measured from the retail discs / work/real/edl.json
CROP_143 = {"w": 3088, "h": 2160, "x": 376, "y": 0}
CANVAS = (1920, 1080)
SDR_TAGS = ["-color_primaries", "bt709", "-color_trc", "bt709",
            "-colorspace", "bt709", "-color_range", "tv"]


def find_exe(name: str, explicit: str | None = None,
             extra: list[str] | None = None) -> str:
    if explicit:
        p = Path(explicit)
        if p.exists():
            return str(p)
        raise SystemExit(f"{name} not found at {explicit}")
    found = shutil.which(name)
    if found:
        return found
    for c in (extra or []):
        p = Path(c)
        if p.exists():
            return str(p)
    raise SystemExit(f"{name} not found in PATH; pass --{name} <path>")


def run(cmd: list[str], quiet: bool = True, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if check and p.returncode != 0:
        tail = "\n".join((p.stderr or "").strip().splitlines()[-12:])
        raise RuntimeError(f"command failed ({p.returncode}):\n{' '.join(cmd)}\n{tail}")
    if not quiet and p.stderr:
        print(p.stderr, file=sys.stderr)
    return p


def run_segment(cmd: list[str], dst: Path, retries: int = 3,
                stall_sec: int = 120) -> None:
    """Run one segment encode with a stall watchdog.

    The libplacebo/Vulkan pipeline occasionally deadlocks while opening the
    device: ffmpeg spins, the GPU is busy, and the output file stays at 0
    bytes forever.  It is intermittent (the same command succeeds on a retry),
    so watch the output file and restart the process if it stops growing.
    """
    last_err = ""
    for attempt in range(1, retries + 1):
        if dst.exists():
            dst.unlink(missing_ok=True)
        err_path = dst.with_suffix(".err")
        last_size = -1
        last_growth = time.time()
        killed = False
        with open(err_path, "w", encoding="utf-8", errors="replace") as ef:
            p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=ef)
            while p.poll() is None:
                time.sleep(5)
                size = dst.stat().st_size if dst.exists() else 0
                if size != last_size:
                    last_size, last_growth = size, time.time()
                elif time.time() - last_growth > stall_sec:
                    p.kill()
                    p.wait()
                    killed = True
                    print(f"    stalled: no output growth for {stall_sec}s; "
                          f"retry {attempt}/{retries}", flush=True)
                    break
        err = err_path.read_text(encoding="utf-8", errors="replace") if err_path.exists() else ""
        if not killed and p.returncode == 0:
            if err.strip():
                print("    ffmpeg notes:", err.strip().splitlines()[-3:], flush=True)
            else:
                err_path.unlink(missing_ok=True)
            return
        last_err = err.strip()
        if not killed:
            print(f"    encode failed ({p.returncode}); retry {attempt}/{retries}",
                  flush=True)
            if last_err:
                print("    " + last_err.splitlines()[-1], flush=True)
        time.sleep(3)
    raise RuntimeError(f"segment failed after {retries} attempts: {dst}\n{last_err[-2000:]}")


def jprobe(ffprobe: str, path: str, args: list[str] | None = None) -> dict:
    cmd = [ffprobe, "-v", "error", *(args or []), "-of", "json", path]
    return json.loads(run(cmd).stdout)


def video_info(ffprobe: str, path: str) -> dict:
    js = jprobe(ffprobe, path, ["-select_streams", "v:0", "-show_streams"])
    st = js["streams"][0]
    fmt = jprobe(ffprobe, path, ["-show_format"])["format"]
    return {"stream": st, "format": fmt,
            "width": int(st.get("width", 0)), "height": int(st.get("height", 0)),
            "codec": st.get("codec_name"), "pix_fmt": st.get("pix_fmt"),
            "fps": st.get("avg_frame_rate") or st.get("r_frame_rate"),
            "duration": float(fmt.get("duration", 0))}


def stream_list(ffprobe: str, path: str) -> list[dict]:
    js = jprobe(ffprobe, path, ["-show_streams"])
    return js["streams"]


def lang_of(st: dict) -> str:
    return (st.get("tags", {}).get("language") or "").lower()


def title_of(st: dict) -> str:
    return st.get("tags", {}).get("title") or ""


def pick_audio(streams: list[dict], mode: str) -> list[dict]:
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    eng = [s for s in audio if lang_of(s) in ("eng", "en")]
    if mode == "none":
        return []
    if mode == "all":
        return audio
    if mode == "eng":
        return eng or audio[:1]
    # eng-ac3 (default): prefer English AC3 5.1, then any English AC3,
    # then English TrueHD, then the first English track, then anything.
    def is_ac3_51(s):
        return s.get("codec_name") == "ac3" and int(s.get("channels", 0)) == 6
    for pred in (is_ac3_51,
                 lambda s: s.get("codec_name") == "ac3",
                 lambda s: s.get("codec_name") == "truehd",
                 lambda s: True):
        for s in (eng or audio):
            if pred(s):
                return [s]
    return audio[:1]


def pick_subs(streams: list[dict], mode: str) -> list[dict]:
    subs = [s for s in streams if s.get("codec_type") == "subtitle"]
    eng = [s for s in subs if lang_of(s) in ("eng", "en")]
    if mode == "none":
        return []
    if mode == "all":
        return subs
    return eng


def x264_cmd(args) -> list[str]:
    # aq-mode=3 is the dark-scene variant; space is 76% near-black gradients.
    params = ("aq-mode=3:aq-strength=1.0:keyint=240:min-keyint=24:"
              "ref=4:bframes=3:rc-lookahead=40")
    return ["-c:v", "libx264", "-preset", args.preset, "-crf", str(args.crf),
            "-tune", "film", "-profile:v", "high", "-level", "4.1",
            "-pix_fmt", "yuv420p", "-x264-params", params]


def nvenc_cmd(args) -> list[str]:
    return ["-c:v", "h264_nvenc", "-preset", args.nvenc_preset, "-tune", "hq",
            "-rc", "constqp", "-qp", str(args.qp), "-profile:v", "high",
            "-pix_fmt", "yuv420p", "-spatial-aq", "1", "-aq-strength", "8",
            "-temporal-aq", "1", "-rc-lookahead", "32", "-bf", "3", "-g", "240",
            "-multipass", "fullres"]


def space_filter(args, out_w: int, out_h: int, active_w: int, pad_x: int) -> str:
    lp = (f"libplacebo=apply_dolbyvision=1:w={active_w}:h={out_h}:"
          "colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv:"
          f"format=yuv420p:tonemapping={args.tonemap}:peak_detect=0:"
          "gamut_mode=perceptual:downscaler=ewa_lanczos:dithering=blue")
    if args.deband:
        lp += (":deband=1:deband_iterations=2:deband_threshold=4:"
               "deband_radius=16:deband_grain=0")
    return (f"crop={CROP_143['w']}:{CROP_143['h']}:{CROP_143['x']}:{CROP_143['y']},"
            f"hwupload,{lp},hwdownload,format=yuv420p,"
            f"pad={out_w}:{out_h}:{pad_x}:0:black,setsar=1")


def earth_filter(args, out_w: int, out_h: int) -> str:
    if out_w == 1920 and out_h == 1080:
        return "format=yuv420p,setsar=1"
    return f"scale={out_w}:{out_h}:flags=lanczos,format=yuv420p,setsar=1"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--edl", required=True)
    ap.add_argument("--bd", default=None,
                    help="1080p SDR Blu-ray (Earth/2.39 frames + 1080p subs)")
    ap.add_argument("--disc1", default=None, help="4K disc 1 (fallback Earth)")
    ap.add_argument("--disc2", default=None, help="4K disc 2 (space / 1.43)")
    ap.add_argument("--donor", default=None,
                    help="hybrid MKV to copy audio/chapters from (default: the EDL's disc1)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None, help="segment dir (default: <out>.parts)")
    ap.add_argument("--ffmpeg", default=None)
    ap.add_argument("--ffprobe", default=None)
    ap.add_argument("--run", action="store_true", help="actually encode")
    ap.add_argument("--proxy", action="store_true", help="960x540 ultrafast preview")
    ap.add_argument("--encoder", choices=["x264", "nvenc"], default="nvenc")
    ap.add_argument("--preset", default="slow", help="x264 preset")
    ap.add_argument("--crf", type=int, default=17)
    ap.add_argument("--nvenc-preset", default="p7")
    ap.add_argument("--qp", type=int, default=18)
    ap.add_argument("--tonemap", default="bt.2446a",
                    choices=["bt.2446a", "bt.2390", "spline", "hable",
                             "mobius", "reinhard", "st2094-40", "st2094-10",
                             "gamma", "linear", "auto"])
    ap.add_argument("--deband", action="store_true",
                    help="light libplacebo deband (helps 8-bit dark gradients)")
    ap.add_argument("--audio", choices=["eng-ac3", "eng", "all", "none"],
                    default="eng-ac3")
    ap.add_argument("--subs", choices=["eng", "all", "none"], default="eng")
    ap.add_argument("--start-seg", type=int, default=0)
    ap.add_argument("--end-seg", type=int, default=-1)
    ap.add_argument("--max-frames", type=int, default=0,
                    help="testing only: cap every segment to N frames")
    ap.add_argument("--chapters-from", choices=["bd", "donor", "none"], default="bd")
    ap.add_argument("--retries", type=int, default=3,
                    help="restart a stalled libplacebo/Vulkan segment")
    args = ap.parse_args()

    extra_ff = [r"D:\PHM\tools\ffmpeg-full\bin\ffmpeg.exe",
                r"D:\PHM\tools\ffmpeg\bin\ffmpeg.exe"]
    extra_fp = [r"D:\PHM\tools\ffmpeg-full\bin\ffprobe.exe",
                r"D:\PHM\tools\ffmpeg\bin\ffprobe.exe"]
    ffmpeg = find_exe("ffmpeg", args.ffmpeg, extra_ff)
    ffprobe = find_exe("ffprobe", args.ffprobe, extra_fp)

    # libplacebo is mandatory for the space segments
    filt = run([ffmpeg, "-hide_banner", "-filters"]).stdout
    if "libplacebo" not in filt:
        raise SystemExit(
            f"{ffmpeg}\n\nThis build has no libplacebo filter.  On Windows use "
            "Gyan's 'release full' build (D:\\PHM\\tools\\ffmpeg-full), not "
            "'release essentials'.  See tools/windows_bootstrap.ps1.")

    edl = json.loads(Path(args.edl).read_text(encoding="utf-8"))
    fps = float(edl["fps"])
    total = int(edl["frames"])
    segs = edl["segments"]
    if sum(int(s["frames"]) for s in segs) != total:
        raise SystemExit(f"EDL segments do not sum to {total} frames")

    disc1 = args.disc1 or edl.get("sources", {}).get("disc1")
    disc2 = args.disc2 or edl.get("sources", {}).get("disc2")
    bd = args.bd
    donor = args.donor or disc1
    if not bd:
        raise SystemExit("--bd is required: the 1080p SDR Blu-ray is the Earth source")
    if not disc2:
        raise SystemExit("--disc2 is required: the 1.43 space source")
    for label, path in (("--bd", bd), ("--disc2", disc2), ("--donor", donor)):
        if not Path(path).exists():
            raise SystemExit(f"{label} not found: {path}")

    # sanity: all inputs are the same film
    bd_info = video_info(ffprobe, bd)
    d2_info = video_info(ffprobe, disc2)
    donor_info = video_info(ffprobe, donor)
    for label, info in (("bd", bd_info), ("disc2", d2_info), ("donor", donor_info)):
        dur = info["duration"]
        expect = total / fps
        if abs(dur - expect) > 1.0:
            print(f"WARNING: {label} duration {dur:.3f}s vs EDL {expect:.3f}s "
                  f"({abs(dur-expect):.2f}s off)", file=sys.stderr)
    if bd_info["width"] != 1920 or bd_info["height"] != 1080:
        raise SystemExit(f"Blu-ray is {bd_info['width']}x{bd_info['height']}, expected 1920x1080")

    # output geometry
    if args.proxy:
        out_w, out_h = 960, 540
        active_w = 772
        pad_x = (out_w - active_w) // 2
    else:
        out_w, out_h = CANVAS
        active_w = CROP_143["w"] // 2
        pad_x = (out_w - active_w) // 2

    work = Path(args.work or (str(args.out) + ".parts")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    out = Path(args.out).resolve()

    # ---------------------------------------------------------------- plan
    plans = []
    end = len(segs) if args.end_seg < 0 else min(len(segs), args.end_seg + 1)
    for s in segs[args.start_seg:end]:
        n = int(s["frames"])
        if args.max_frames:
            n = min(n, args.max_frames)
        start_t = int(s["start_frame"]) / fps
        src = bd if s["source"] == "disc1" else disc2
        kind = "earth" if s["source"] == "disc1" else "space"
        dst = work / f"seg_{int(s['id']):04d}_{s['source']}_f{int(s['start_frame']):07d}.mkv"
        vf = (earth_filter(args, out_w, out_h) if kind == "earth"
              else space_filter(args, out_w, out_h, active_w, pad_x))
        cmd = [ffmpeg, "-v", "error", "-nostdin", "-y", "-nostats",
               "-ss", f"{start_t:.6f}", "-i", src,
               "-map", "0:v:0", "-an", "-sn", "-dn",
               "-frames:v", str(n)]
        if kind == "space":
            cmd += ["-init_hw_device", "vulkan"]
        cmd += ["-vf", vf]
        cmd += (nvenc_cmd(args) if args.encoder == "nvenc" and not args.proxy
                else x264_cmd(args) if not args.proxy else
                ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
                 "-pix_fmt", "yuv420p"])
        cmd += SDR_TAGS + ["-f", "matroska", str(dst)]
        plans.append({"id": int(s["id"]), "kind": kind, "source": s["source"],
                      "frames": n, "dst": dst, "cmd": cmd,
                      "start_frame": int(s["start_frame"])})

    # ---------------------------------------------------------------- concat
    concat_txt = work / "concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p['dst'].as_posix()}'" for p in plans) + "\n")
    concat_mkv = work / "concat.mkv"
    concat_cmd = [ffmpeg, "-v", "error", "-y", "-f", "concat", "-safe", "0",
                  "-i", str(concat_txt), "-map", "0:v:0", "-c", "copy",
                  str(concat_mkv)]

    # ---------------------------------------------------------------- mux
    donor_streams = stream_list(ffprobe, donor)
    bd_streams = stream_list(ffprobe, bd)
    audio = pick_audio(donor_streams, args.audio)
    subs = pick_subs(bd_streams, args.subs) or pick_subs(donor_streams, args.subs)
    # AC3 5.1 first, then stereo, then lossless: the compatible track is default
    def akey(s):
        return (0 if (s.get("codec_name") == "ac3" and int(s.get("channels", 0)) == 6)
                else 1 if s.get("codec_name") == "ac3" else 2)
    audio = sorted(audio, key=akey)

    total_dur = sum(p["frames"] for p in plans) / fps
    mux_cmd = [ffmpeg, "-v", "error", "-y",
               "-f", "concat", "-safe", "0", "-i", str(concat_txt),
               "-i", donor, "-i", bd,
               "-map", "0:v:0"]
    for s in audio:
        mux_cmd += ["-map", f"1:{s['index']}"]
    for s in subs:
        mux_cmd += ["-map", f"2:{s['index']}"]
    mux_cmd += ["-c", "copy", "-t", f"{total_dur:.6f}",
                "-disposition:v:0", "default"]
    if args.chapters_from == "bd":
        mux_cmd += ["-map_chapters", "2"]
    elif args.chapters_from == "donor":
        mux_cmd += ["-map_chapters", "1"]
    else:
        mux_cmd += ["-map_chapters", "-1"]
    # first selected audio is the default; all others are not
    for i in range(len(audio)):
        mux_cmd += ["-disposition:a:%d" % i, "default" if i == 0 else "0"]
    for i in range(len(subs)):
        mux_cmd += ["-disposition:s:%d" % i, "0"]
    mux_cmd += ["-metadata", "title=Project Hail Mary (max-image hybrid edit, 1080p SDR)",
                "-metadata:s:v:0", "title=1080p SDR (BD-matched)",
                "-max_muxing_queue_size", "4096",
                "-f", "matroska", str(out)]

    # ---------------------------------------------------------------- report
    print(f"ffmpeg         : {ffmpeg}")
    print(f"EDL            : {args.edl}  {total:,} frames = {total/fps/60:.2f} min")
    print(f"segments       : {len(plans)} (earth from Blu-ray, space from disc 2)")
    print(f"canvas         : {out_w}x{out_h}  space 1.43: {active_w}x{out_h} at x={pad_x}")
    print(f"encoder        : {('h264_nvenc qp' + str(args.qp)) if args.encoder == 'nvenc' and not args.proxy else ('x264 ' + args.preset + ' crf' + str(args.crf))}")
    print(f"tone map       : {args.tonemap}" + (" + deband" if args.deband else ""))
    print(f"audio          : {len(audio)} track(s): " +
          ", ".join(f"{s.get('codec_name')} {s.get('channels')}ch {lang_of(s)}" for s in audio))
    print(f"subtitles      : {len(subs)} track(s) from Blu-ray")
    print(f"work dir       : {work}")
    print(f"output         : {out}")

    if not args.run:
        print("\n(plan only -- add --run to encode)")
        return 0

    # ---------------------------------------------------------------- run
    t0 = time.time()
    for i, p in enumerate(plans, 1):
        mark = p["dst"].with_suffix(".done")
        if mark.exists() and p["dst"].exists() and mark.read_text().strip() == str(p["frames"]):
            print(f"[{i}/{len(plans)}] skip   {p['dst'].name}", flush=True)
            continue
        if p["dst"].exists():
            p["dst"].unlink(missing_ok=True)
        mark.unlink(missing_ok=True)
        print(f"[{i}/{len(plans)}] {p['kind']:5s} {p['frames']:6d}f "
              f"start={p['start_frame']:7d} -> {p['dst'].name}", flush=True)
        t1 = time.time()
        run_segment(p["cmd"], p["dst"], retries=args.retries)
        mark.write_text(str(p["frames"]))
        el = time.time() - t1
        print(f"    done in {el/60:.1f} min "
              f"({p['frames']/max(el,1e-9):.1f} fps)", flush=True)

    print("concatenating ...", flush=True)
    run(concat_cmd)

    print("muxing audio/subs/chapters ...", flush=True)
    run(mux_cmd)

    print(f"\nwrote {out}  ({out.stat().st_size/1e9:.2f} GB) "
          f"in {(time.time()-t0)/60:.1f} min", flush=True)

    # ---------------------------------------------------------------- verify
    info = video_info(ffprobe, str(out))
    st = info["stream"]
    print(f"video          : {st.get('codec_name')} {st.get('profile')} "
          f"{info['width']}x{info['height']} {st.get('pix_fmt')}")
    print(f"colour         : {st.get('color_primaries')} / {st.get('color_transfer')} / "
          f"{st.get('color_space')} / {st.get('color_range')}")
    print(f"frames         : {st.get('nb_frames') or 'n/a'}")
    bad = []
    if info["width"] != out_w or info["height"] != out_h:
        bad.append("resolution")
    if st.get("codec_name") != "h264":
        bad.append("codec")
    if st.get("pix_fmt") != "yuv420p":
        bad.append("pix_fmt")
    if st.get("color_primaries") != "bt709" or st.get("color_transfer") != "bt709" \
            or st.get("color_space") != "bt709":
        bad.append("colour tags")
    if bad:
        print(f"WARNING: output failed checks: {', '.join(bad)}", file=sys.stderr)
        return 2
    print("OK: 1080p H.264 High, 8-bit yuv420p, BT.709 SDR")
    return 0


if __name__ == "__main__":
    sys.exit(main())
