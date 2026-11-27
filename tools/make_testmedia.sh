#!/usr/bin/env bash
# Build two synthetic "VAR discs" that mimic Project Hail Mary's two UHDs, so the
# whole toolchain (bar detection -> EDL -> render -> QC) can be validated before
# any real disc is ripped.
#
#   testA.mkv  -- 1.78:1 space filling a 3840x2160 canvas, 2.39:1 earth letterboxed
#                 (mirrors disc 1: constant image WIDTH 3840)
#   testB.mkv  -- 1.43:1 space pillarboxed (3088 wide), earth windowboxed
#                 (mirrors disc 2: constant image WIDTH 3088)
#
# Both derive from the SAME 3840x2160 master, so testB's space is a pure centre
# crop of testA's space.  phm_verify.py should therefore report near-identical
# frames at zero horizontal offset -- the exact question we must answer about
# the real discs.
#
# Timeline (24 fps): 6s each unless noted
#   0 space | 1 earth | 2 space | 3 earth | 4 earth | 5 space | 6 space | 7 earth | 8 space(12s)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p work/test

FPS=24
COMMON=(-c:v libx265 -preset ultrafast -crf 20 -pix_fmt yuv420p10le \
        -x265-params log-level=error:repeat-headers=1)
PLAN="0:6:space 1:6:earth 2:6:space 3:6:earth 4:6:earth 5:6:space 6:6:space 7:6:earth 8:12:space"

build() { # build <outfile> <A|B>
  local out=$1 mode=$2
  local inputs=() filter="" labels="" n=0

  for item in $PLAN; do
    IFS=: read -r i d kind <<<"$item"
    inputs+=(-f lavfi -i "testsrc2=s=3840x2160:r=${FPS}:d=${d}")

    if [[ "$mode" == "A" ]]; then
      if [[ "$kind" == "space" ]]; then
        filter+="[${n}]setsar=1,format=yuv420p10le[v${n}];"
      else
        filter+="[${n}]scale=3840:1608,pad=3840:2160:0:276:black,setsar=1,format=yuv420p10le[v${n}];"
      fi
    else
      if [[ "$kind" == "space" ]]; then
        filter+="[${n}]crop=3088:2160:376:0,setsar=1,pad=3840:2160:376:0:black,format=yuv420p10le[v${n}];"
      else
        filter+="[${n}]scale=3088:1292,setsar=1,pad=3840:2160:376:434:black,format=yuv420p10le[v${n}];"
      fi
    fi
    labels+="[v${n}]"
    n=$((n + 1))
  done

  ffmpeg -v error -y "${inputs[@]}" \
    -filter_complex "${filter}${labels}concat=n=${n}:v=1:a=0[out]" \
    -map "[out]" "${COMMON[@]}" "$out"
}

[ -f work/test/testA.mkv ] || { echo "building testA..."; build work/test/testA.mkv A; }
[ -f work/test/testB.mkv ] || { echo "building testB..."; build work/test/testB.mkv B; }

for f in work/test/testA.mkv work/test/testB.mkv; do
  printf '%-24s ' "$f"
  ffprobe -v error -select_streams v:0 -show_entries stream=width,height,nb_frames,r_frame_rate \
    -of csv=p=0 "$f"
done
