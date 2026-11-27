#!/usr/bin/env bash
# Build a small fixture that reproduces a MATTE-LEAK ratio transition, so the
# human-review tooling (phm_bars --dump-bands + phm_review) can be validated.
#
# 960x540 @ 24fps, 6 s:
#   0.0-2.0s  space   : full frame
#   2.0-2.83s transition: bars grow 0 -> 69px per side, but the bar area shows
#                        the image at ~16% (this is the "bleed"), so the outer
#                        band is neither pure black nor picture-level
#   2.83-6.0s earth   : 2.39 letterboxed, pure black bars
#
# The strict detector will call the transition frames 'full' (space) because the
# band is not black.  That is exactly the failure mode phm_review + a human
# override exist to fix.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p work/test

OUT=work/test/leakT.mkv
[ -f "$OUT" ] && { echo "$OUT exists"; exit 0; }

ffmpeg -v error -y \
  -f lavfi -i "testsrc2=s=960x540:r=24:d=2" \
  -f lavfi -i "testsrc2=s=960x540:r=24:d=0.8334" \
  -f lavfi -i "testsrc2=s=960x540:r=24:d=3.1666" \
  -filter_complex "
    [0]setsar=1,format=yuv420p10le[s];
    [2]scale=960:402,pad=960:540:0:69:black,setsar=1,format=yuv420p10le[e];
    [1]setsar=1,format=yuv420p10le[base];
    color=c=black:s=960x540:r=24:d=0.8334,format=rgba,
      geq=r=0:g=0:b=0:a='if(lt(Y,69*(N+1)/20),215,if(gte(Y,H-69*(N+1)/20),215,0))'[matte];
    [base][matte]overlay=0:0:format=auto,format=yuv420p10le,trim=end_frame=20,setpts=PTS-STARTPTS[t];
    [s][t][e]concat=n=3:v=1:a=0[out]" \
  -map "[out]" -c:v libx265 -preset ultrafast -crf 18 -pix_fmt yuv420p10le \
  -x265-params log-level=error:repeat-headers=1 "$OUT"

ffprobe -v error -select_streams v:0 -show_entries stream=width,height,nb_frames,r_frame_rate \
  -of csv=p=0 "$OUT"
