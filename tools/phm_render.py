#!/usr/bin/env python3
"""
phm_render.py -- render the EDL to a finished MKV.  Cross-platform (Linux/Windows).

Design choices that matter:
  * SEGMENT-MODE, not one giant filtergraph.  Each EDL segment is one ffmpeg
    call, then the pieces are concatenated with `-c copy`.  Resumable (a long
    encode WILL be interrupted), inspectable, and identical encoder settings mean
    the concat is lossless.
  * EVERY segment is already/again 3840x2160, so nothing is rescaled except the
    deliberate 1.43 crop.
  * Video is re-encoded ONCE.  Audio, subtitles and chapters are STREAM-COPIED
    from disc 1 -> zero A/V drift, bit-perfect Atmos.
  * The run loop is Python, not bash, so the same command works on Windows.

Encoders
    --encoder x265    best quality per bit; ~6-11 h for 156 min on 8 cores
    --encoder nvenc   Turing/Ampere+ NVENC; minutes, larger files.  NVENC cannot
                      write HDR10 mastering-display/MaxCLL SEI, so after muxing we
                      re-mux with mkvmerge to put the metadata in the Matroska
                      Colour element (which players actually read).
                      Run tools/phm_bench.py first -- dark starfields are exactly
                      where a fast encoder shows banding.

Usage
    phm_render.py --edl work/edl.json --out out/final.mkv --run
    phm_render.py --edl work/edl.json --out out/final.mkv --encoder nvenc --cq 18 --run
    phm_render.py --edl work/edl.json --out out/preview.mkv --proxy --run
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_MD = "G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,1)"
DEFAULT_CL = "1000,400"

# x265 (HDR10 SEI written by the encoder itself)
def x265_params(md: str, cl: str) -> str:
    return ("log-level=error:repeat-headers=1:info=0:range=limited:"
            "colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:"
            f"master-display={md}:max-cll={cl}:hdr10=1")


def probe(path: str, extra: list[str]) -> str:
    return subprocess.run(["ffprobe", "-v", "error", *extra, "-of", "json", path],
                          capture_output=True, text=True, check=True).stdout


def hdr_metadata(path: str) -> dict:
    """Best-effort HDR10 metadata from the source (values in cd/m2 / 0.00002 units)."""
    out = {"master_display": DEFAULT_MD, "max_cll": DEFAULT_CL,
           "max_luminance": 1000.0, "min_luminance": 0.0001,
           "max_content": 1000, "max_average": 400,
           "primaries": "9", "transfer": "16", "matrix": "9"}

    def rat(v):
        if isinstance(v, dict):
            return float(v.get("num", 0)) / float(v.get("den", 1) or 1)
        return float(v)

    try:
        js = json.loads(probe(path, ["-select_streams", "v:0", "-show_frames",
                                     "-read_intervals", "%+#1",
                                     "-show_entries", "frame=side_data_list"]))
        md = cll = None
        for f in js.get("frames", []):
            for sd in f.get("side_data_list", []):
                t = sd.get("side_data_type", "")
                if "Mastering display" in t:
                    md = sd
                if "Content light" in t or "Light Level" in t:
                    cll = sd
        if md:
            g = [((rat(p.get("x")), rat(p.get("y")))) for p in md.get("display_primaries", [])]
            wp = md.get("white_point") or {}
            wx, wy = rat(wp.get("x", 0.3127)), rat(wp.get("y", 0.3290))
            maxl, minl = rat(md.get("max_luminance", 1000)), rat(md.get("min_luminance", 0.0001))
            if len(g) == 3:
                (gx, gy), (bx, by), (rx, ry) = g
                f = lambda v: int(round(v * 50000))
                out["master_display"] = (
                    f"G({f(gx)},{f(gy)})B({f(bx)},{f(by)})R({f(rx)},{f(ry)})"
                    f"WP({f(wx)},{f(wy)})L({int(round(maxl*10000))},{max(int(round(minl*10000)),1)})")
                out.update({
                    "max_luminance": maxl, "min_luminance": minl,
                    "primaries": str(int(round(gx * 0 + 9))),   # BT.2020
                    "transfer": "16", "matrix": "9",
                    # mkvmerge chromaticity order: red x,y green x,y blue x,y
                    "chromaticity": f"{rx:.6f},{ry:.6f},{gx:.6f},{gy:.6f},{bx:.6f},{by:.6f}",
                    "white_point": f"{wx:.6f},{wy:.6f}",
                })
        if cll:
            out["max_content"] = int(rat(cll.get("max_content", 1000)))
            out["max_average"] = int(rat(cll.get("max_average", 400)))
            out["max_cll"] = f"{out['max_content']},{out['max_average']}"
    except Exception as e:  # noqa: BLE001
        print(f"  (HDR metadata probe failed: {e}; using defaults)", file=sys.stderr)
    return out


def seg_frames(path: Path, cache: dict) -> int:
    if not path.exists():
        return -1
    st = path.stat()
    key = (str(path), st.st_size, int(st.st_mtime))
    if key in cache:
        return cache[key]
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames",
             "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=180).stdout.strip()
        n = int(out) if out.isdigit() else -1
    except Exception:  # noqa: BLE001
        n = -1
    cache[key] = n
    return n


def human(n: float) -> str:
    return f"{n/1e9:.2f} GB" if n > 1e9 else f"{n/1e6:.1f} MB"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--edl", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None, help="segment dir (default: <out>.parts)")
    ap.add_argument("--run", action="store_true", help="actually encode (default: plan only)")
    ap.add_argument("--proxy", action="store_true", help="960x540 ultrafast preview")
    ap.add_argument("--encoder", choices=["x265", "nvenc"], default="x265")
    ap.add_argument("--preset", default="slow", help="x265 preset (slow/slower/medium...)")
    ap.add_argument("--nvenc-preset", default="p7", help="nvenc preset p1..p7")
    ap.add_argument("--crf", type=int, default=16, help="x265 CRF")
    ap.add_argument("--cq", type=int, default=19, help="nvenc QP (constqp mode)")
    ap.add_argument("--nvenc-multipass", action="store_true",
                    help="slower (~1.7x) but slightly better quality")
    ap.add_argument("--audio-from", default=None, help="default: edl sources.disc1")
    ap.add_argument("--video-only", action="store_true", help="stop after concat")
    ap.add_argument("--container-hdr", choices=["auto", "always", "never"], default="auto",
                    help="write HDR10 metadata into the Matroska Colour element via mkvmerge "
                         "(auto = only when the encoder cannot, i.e. nvenc)")
    ap.add_argument("--emit-script", default=None, help="also write a bash script (Linux convenience)")
    args = ap.parse_args()

    edl = json.loads(Path(args.edl).read_text())
    fps = edl["fps"]
    cw, ch = edl["geometry"]["canvas"]
    crop = dict(edl["geometry"]["crop143"])
    if args.proxy:
        sx = 960 / cw
        cw, ch = 960, 540
        crop = {"w": round(crop["w"] * sx / 2) * 2, "h": 540,
                "x": round(crop["x"] * sx / 2) * 2, "y": 0}

    out = Path(args.out).resolve()
    audio_from = args.audio_from or edl["sources"]["disc1"]
    for src in (*edl["sources"].values(), audio_from):
        src_path = Path(src).resolve()
        if out == src_path or (out.exists() and src_path.exists() and out.samefile(src_path)):
            ap.error("--out must not overwrite an input file")

    work = Path(args.work or (str(args.out) + ".parts")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    meta = hdr_metadata(audio_from)
    nvenc = args.encoder == "nvenc" and not args.proxy
    if args.proxy:
        args.preset, args.crf, args.cq = "ultrafast", 28, 28
        args.nvenc_preset = "p1"

    # ---------------------------------------------------------------- commands
    plans = []
    for s in edl["segments"]:
        src = edl["sources"][s["source"]]
        # Include the source frame in the name: segment ids repeat across
        # different EDLs (e.g. two previews), and a frame-count-only resume check
        # would happily reuse a same-length segment from an unrelated timecode.
        src_start = int(s.get("src_start_frame", s["start_frame"]))
        # key by source frame AND source file: an override that moves a segment
        # from disc2 to disc1 must not look "already done"
        dst = (work / f"seg_{s['id']:04d}_{s['source']}_f{src_start:07d}.mkv").resolve()
        if s["action"] == "crop143":
            vf = (f"crop={crop['w']}:{crop['h']}:{crop['x']}:{crop['y']},"
                  f"pad={cw}:{ch}:{crop['x']}:{crop['y']}:black")
        else:
            vf = "null"
        if args.proxy:
            vf += f",scale={cw}:{ch}"
        vf += ",format=p010le" if nvenc else ",format=yuv420p10le"

        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-stats",
               "-ss", f"{s.get('src_start_frame', s['start_frame']) / fps:.6f}",
               "-i", src,
               "-map", "0:v:0", "-an", "-sn", "-dn",
               "-frames:v", str(s["frames"]), "-vf", vf]
        if nvenc:
            # constqp: `-rc vbr -cq` produced byte-identical output at every level
            # on this build, so CQ was a no-op.  -qp is verified to differentiate.
            cmd += ["-c:v", "hevc_nvenc", "-preset", args.nvenc_preset, "-tune", "hq",
                    "-profile:v", "main10", "-pix_fmt", "p010le",
                    "-rc", "constqp", "-qp", str(args.cq),
                    "-spatial-aq", "1", "-aq-strength", "8", "-temporal-aq", "1",
                    "-rc-lookahead", "32", "-bf", "3", "-b_ref_mode", "2", "-g", "240"]
            if args.nvenc_multipass:
                cmd += ["-multipass", "fullres"]
        else:
            cmd += ["-c:v", "libx265", "-preset", args.preset, "-crf", str(args.crf),
                    "-pix_fmt", "yuv420p10le",
                    "-x265-params", x265_params(meta["master_display"], meta["max_cll"])]
        cmd += ["-color_primaries", "bt2020", "-color_trc", "smpte2084",
                "-colorspace", "bt2020nc", "-color_range", "tv",
                "-f", "matroska", str(dst)]
        plans.append({"id": s["id"], "kind": s["kind"], "frames": s["frames"],
                      "start_frame": s["start_frame"], "dst": dst, "cmd": cmd})

    total_frames = sum(p["frames"] for p in plans)

    concat_list = (work / "concat.txt")
    concat_paths = [p["dst"].as_posix().replace("'", "'\\''") for p in plans]
    concat_list.write_text("\n".join(f"file '{path}'" for path in concat_paths) + "\n", encoding="utf-8")
    concat_mkv = (work / "concat.mkv").resolve()
    concat_cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                  "-i", str(concat_list), "-map", "0:v:0", "-c", "copy", str(concat_mkv)]

    # NVENC cannot write the HDR10 SEI, so the metadata has to go into the
    # container.  That needs mkvmerge; without it we must NOT stage, or the file
    # would be written to the staging path and never promoted to --out.
    have_mkvmerge = shutil.which("mkvmerge") is not None
    want_container = args.container_hdr == "always" or (args.container_hdr == "auto" and nvenc)
    container_pass = want_container and have_mkvmerge
    staged = (work / "mux.mkv").resolve()

    # map only streams that actually exist in the donor file, and say so out loud
    try:
        st = json.loads(probe(audio_from, ["-show_streams"]))["streams"]
    except Exception:  # noqa: BLE001
        st = []
    has_audio = any(x.get("codec_type") == "audio" for x in st)
    has_subs = any(x.get("codec_type") == "subtitle" for x in st)
    if not has_audio:
        print("WARNING: no audio stream found in --audio-from; rendering silent video",
              file=sys.stderr)
    mux_cmd = ["ffmpeg", "-v", "error", "-y",
               "-i", str(concat_mkv), "-i", audio_from,
               "-map", "0:v:0"]
    if has_audio:
        mux_cmd += ["-map", "1:a"]
    if has_subs:
        mux_cmd += ["-map", "1:s?"]
    # -t is essential: without it `-c copy` pulls the donor's FULL audio streams,
    # so a 16s preview would carry 156 minutes of Atmos (7+ GB of audio).
    mux_cmd += ["-t", f"{total_frames / fps:.6f}"]
    mux_cmd += ["-c", "copy", "-map_chapters", "1",
               "-metadata", "title=Project Hail Mary (max-image hybrid edit)",
               "-metadata:s:v:0", "title=Max-image hybrid edit",
               str(staged if container_pass else out)]

    mkvm_cmd = None
    if container_pass:
        mkvm_cmd = ["mkvmerge", "-o", str(out), "--colour-primaries", "0:9",
                    "--colour-transfer-characteristics", "0:16",
                    "--colour-matrix-coefficients", "0:9",
                    "--max-content-light", f"0:{meta['max_content']}",
                    "--max-frame-light", f"0:{meta['max_average']}",
                    "--max-luminance", f"0:{meta['max_luminance']:g}",
                    "--min-luminance", f"0:{meta['min_luminance']:g}"]
        if meta.get("chromaticity"):
            mkvm_cmd += ["--chromaticity-coordinates", f"0:{meta['chromaticity']}"]
        if meta.get("white_point"):
            mkvm_cmd += ["--white-colour-coordinates", f"0:{meta['white_point']}"]
        mkvm_cmd.append(str(staged))

    print(f"EDL segments   : {len(plans)}")
    print(f"expected frames: {total_frames} = {total_frames/fps/60:.2f} min")
    print(f"canvas         : {cw}x{ch}   1.43 crop: {crop['w']}x{crop['h']}+{crop['x']}+{crop['y']}")
    print(f"encoder        : {('hevc_nvenc ' + args.nvenc_preset + ' cq' + str(args.cq)) if nvenc else ('x265 ' + args.preset + ' crf' + str(args.crf))}")
    print(f"HDR10 source   : {meta['master_display']}  MaxCLL {meta['max_cll']}")
    if want_container:
        if mkvm_cmd:
            print("container HDR  : mkvmerge pass (NVENC writes no SEI)")
        else:
            print("container HDR  : WARNING - mkvmerge not found, HDR10 static metadata "
                  "will be MISSING (install MKVToolNix)")
    print(f"work dir       : {work}")

    if args.emit_script:
        lines = ["#!/usr/bin/env bash", "set -euo pipefail"]
        for p in plans:
            q = lambda s: "'" + s.replace("'", "'\\''") + "'"
            lines.append(f"if [ \"$(ffprobe -v error -select_streams v:0 -count_frames "
                         f"-show_entries stream=nb_read_frames -of csv=p=0 {q(str(p['dst']))} "
                         f"2>/dev/null)\" != \"{p['frames']}\" ]; then "
                         + " ".join(q(c) for c in p["cmd"]) + "; fi")
        lines.append(" ".join(q(c) for c in concat_cmd))
        lines.append(" ".join(q(c) for c in mux_cmd))
        if mkvm_cmd:
            lines.append(" ".join(q(c) for c in mkvm_cmd))
        Path(args.emit_script).write_text("\n".join(lines) + "\n")
        print(f"bash script    : {args.emit_script}")

    if not args.run:
        print("(plan only -- add --run to encode)")
        return 0

    # ------------------------------------------------------------------- run
    t0 = time.time()
    done = 0
    for i, p in enumerate(plans, 1):
        # Completion marker, not a frame count.  Counting frames means decoding
        # the whole segment (8+ min at 4K), which times out and makes the resume
        # check fail -- so every invocation re-encoded finished work.
        mark = p["dst"].with_suffix(".done")
        if mark.exists() and p["dst"].exists() and mark.read_text().strip() == str(p["frames"]):
            print(f"[{i}/{len(plans)}] skip seg {p['id']:04d} ({p['kind']})", flush=True)
            done += 1
            continue
        if p["dst"].exists():
            p["dst"].unlink(missing_ok=True)   # partial or unverified
        mark.unlink(missing_ok=True)
        print(f"[{i}/{len(plans)}] seg {p['id']:04d} {p['kind']:10s} "
              f"f{p['start_frame']} +{p['frames']} ...", flush=True)
        rc = subprocess.call(p["cmd"])
        if rc != 0:
            print(f"FAILED on segment {p['id']} (rc={rc})", file=sys.stderr)
            return rc
        if not p["dst"].exists() or p["dst"].stat().st_size == 0:
            print(f"FAILED: seg {p['id']} produced no output", file=sys.stderr)
            return 1
        mark.write_text(str(p["frames"]))
        done += 1
        el = time.time() - t0
        print(f"    {done}/{len(plans)} done, {el/60:.1f} min elapsed", flush=True)

    print("concatenating ...", flush=True)
    if subprocess.call(concat_cmd) != 0:
        print("concat failed", file=sys.stderr)
        return 1
    if args.video_only:
        shutil.copyfile(concat_mkv, out)
        print(f"wrote {out} (video only)")
        return 0

    print("muxing audio/subs/chapters ...", flush=True)
    if subprocess.call(mux_cmd) != 0:
        print("mux failed", file=sys.stderr)
        return 1
    if mkvm_cmd:
        print("writing HDR10 container metadata ...", flush=True)
        if subprocess.call(mkvm_cmd) != 0:
            print("mkvmerge failed (HDR10 container metadata not written)", file=sys.stderr)
            return 1
        staged.unlink(missing_ok=True)

    size = out.stat().st_size
    print(f"\nwrote {out}  {human(size)}  in {(time.time()-t0)/60:.1f} min")
    print(f"verify: python3 tools/phm_check.py --edl {args.edl} --mkv {out} --step 2")
    return 0


if __name__ == "__main__":
    sys.exit(main())
