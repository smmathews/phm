#!/usr/bin/env python3
"""
phm_edl.py -- turn measured matte geometry into a locked, reviewable edit
decision list (EDL) of frame-accurate segments.

Inputs:  work/disc1.bars.json, work/disc2.bars.json  (+ optional shot lists,
         + optional overrides.csv for hand corrections)

Mapping (this is the whole editorial logic):
    disc 1:  state 'full'  -> SPACE   (1.78:1, fills the 3840x2160 canvas)
    disc 1:  state 'scope' -> EARTH   (2.39:1, letterboxed, full 3840 width)
    disc 2:  state 'tall'  -> SPACE   (1.43:1, pillarboxed to 3088 wide)
    disc 2:  state 'window'-> EARTH   (2.39:1 windowboxed inside 1.43 container)

Two render strategies:
    --strategy two-source   SPACE comes from disc 2 as-is (it is already
                            pillarboxed in a 3840x2160 canvas), EARTH from disc 1
                            as-is (full width).  Nothing is filtered.
    --strategy one-source   Everything from disc 1.  SPACE is a centre crop
                            3088x2160@376,0 re-padded to 3840x2160; EARTH passes
                            through.  Valid only if phm_verify.py proves disc 2's
                            1.43 is a pure centre crop of disc 1's 1.78.

Either way every segment is already/again 3840x2160, so segments concatenate
losslessly.

Usage:
    phm_edl.py --a work/disc1.bars.json --b work/disc2.bars.json \
               --strategy one-source --out work/edl.json \
               --overrides work/overrides.csv --shots-a work/disc1.shots.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

SPACE_STATES = {"full", "tall"}
EARTH_STATES = {"scope", "window"}
# 'transition' is HUMAN-ASSIGNED only (see phm_review.py): the matte-leak
# dissolve around a ratio change.  Those frames are always taken from the 16:9
# disc, uncropped, because that disc's leak band is 276px vs 434px on the 1.43
# disc -- same bleed, ~57% less prominent.
KINDS = {"space", "earth", "transition"}


def load(path: str) -> dict:
    return json.loads(Path(path).read_text())


def expand_runs(bars: dict) -> list[str]:
    """Expand run list into a per-frame state list."""
    n = bars["frames"]
    states = ["full"] * n
    for r in bars["runs"]:
        for i in range(r["start"], r["end"] + 1):
            if 0 <= i < n:
                states[i] = r["state"]
    return states


def tc(frame: int, fps: float) -> str:
    s = frame / fps
    return f"{int(s//3600):02d}:{int((s%3600)//60):02d}:{s%60:06.3f}"


def read_overrides(path: str | None) -> list[dict]:
    if not path or not Path(path).exists():
        return []
    rows = []
    with open(path, newline="") as fh:
        for row in csv.DictReader(
            (ln for ln in fh if not ln.lstrip().startswith("#"))
        ):
            try:
                rows.append({
                    "start": int(row["start_frame"]),
                    "end": int(row["end_frame"]),
                    "kind": row["kind"].strip().lower(),
                    "note": (row.get("note") or "").strip(),
                })
            except (KeyError, ValueError, AttributeError):
                continue
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", required=True, help="bars json for the 16:9 disc (disc 1)")
    ap.add_argument("--b", required=True, help="bars json for the 1.43 disc (disc 2)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--strategy", choices=["auto", "two-source", "one-source"], default="auto",
                    help="auto: read --verify and pick one-source only if disc2's 1.43 is a "
                         "pure centre crop of disc1's 1.78 (pixel-identical result, best quality)")
    ap.add_argument("--verify", default=None,
                    help="verify.json -- supplies the strategy decision and the exact "
                         "measured 1.43 crop rectangle")
    ap.add_argument("--crop", default=None, help="override crop as WxH+X+Y")
    ap.add_argument("--min-sliver", type=int, default=None,
                    help="segments shorter than this many frames are absorbed into a "
                         "disc-1 neighbour.  Default: 24 with no overrides (auto map), "
                         "2 with --overrides (a hand-made map is authoritative, so even a "
                         "3-frame insert survives)")
    ap.add_argument("--overscan", type=int, default=0,
                    help="frames to extend SPACE segments each side (safe on hard cuts)")
    ap.add_argument("--overrides", default=None)
    ap.add_argument("--shots-a", default=None, help="shot list to validate boundaries")
    ap.add_argument("--cut-tol", type=int, default=3, help="frames of tolerance vs a real cut")
    args = ap.parse_args()

    A, B = load(args.a), load(args.b)
    fps = A["fps"]
    if args.min_sliver is None:
        args.min_sliver = 2 if args.overrides else 24

    # ---- strategy + exact crop rectangle, from phm_verify.json -------------
    vpath = Path(args.verify) if args.verify else Path(args.out).with_name("verify.json")
    verify = json.loads(vpath.read_text()) if vpath.exists() else None
    if args.strategy == "auto":
        if not verify:
            print(f"ERROR: --strategy auto needs phm_verify output (looked for {vpath}). "
                  f"Run phm_verify.py, or pass --strategy one-source|two-source explicitly.",
                  file=sys.stderr)
            return 2
        pure = next((c for c in verify.get("checks", [])
                     if c["check"].startswith("disc2 1.43 is a pure centre crop")), None)
        args.strategy = "one-source" if (pure and pure["pass"]) else "two-source"
        print(f"strategy: {args.strategy} (from {vpath.name}: "
              f"{'pure centre crop' if pure and pure['pass'] else 'reframed or unverified'})")

    crop143 = None
    if verify and verify.get("geometry"):
        g = verify["geometry"]
        rect = g.get("disc2_space") or g.get("disc1_space")
        if rect:
            # Derive the crop from the BAR, not the image width: a measured
            # rectangle over-reports by a pixel of encoder ringing at the matte
            # edge, and an odd width breaks 4:2:0 chroma alignment.  Snapping the
            # bar to an even number keeps the image exactly as disc 2 shows it.
            sw, sh = int(A["src_width"]), int(A["src_height"])
            bar = max(0, round(int(rect[0]) / 2) * 2)
            top = max(0, round(int(rect[1]) / 2) * 2)
            w = min(sw, sw - 2 * bar)
            h = min(sh, sh - 2 * top)
            crop143 = {"w": w, "h": h, "x": (sw - w) // 2, "y": (sh - h) // 2,
                       "measured": {"rect": [int(v) for v in rect], "bar_px": bar,
                                    "note": "snapped to even; width = canvas - 2*bar"}}
    if args.crop:
        w, h, x, y = [int(v) for v in args.crop.replace("x", "+").split("+")]
        crop143 = {"w": w, "h": h, "x": x, "y": y}
    na, nb = A["frames"], B["frames"]
    if na != nb:
        print(f"WARNING: frame counts differ: disc1={na} disc2={nb} ({na-nb:+d})")

    sa, sb = expand_runs(A), expand_runs(B)

    # ---- per-frame editorial kind -----------------------------------------
    kind: list[str | None] = []
    disagree = 0
    for i in range(na):
        ka = "space" if sa[i] in SPACE_STATES else ("earth" if sa[i] in EARTH_STATES else None)
        kb = "space" if (i < nb and sb[i] in SPACE_STATES) else ("earth" if (i < nb and sb[i] in EARTH_STATES) else None)
        # D1 is the authority: its space has NO matte at all, so "no bars" is a
        # far more robust signal than D2's windowboxed geometry (which measures
        # 18% irregular on the real disc).  D2 is a source and a cross-check only.
        k = ka or kb
        if ka and kb and ka != kb:
            disagree += 1
        if k is None:                     # black / irregular: inherit previous
            k = kind[-1] if kind else "space"
        kind.append(k)

    # ---- overrides ---------------------------------------------------------
    applied = []
    for ov in read_overrides(args.overrides):
        if ov["kind"] in KINDS:
            for i in range(max(0, ov["start"]), min(na, ov["end"] + 1)):
                kind[i] = ov["kind"]
            applied.append(ov)

    # ---- build segments ----------------------------------------------------
    segs: list[list] = []
    for i, k in enumerate(kind):
        if segs and segs[-1][0] == k:
            segs[-1][2] = i + 1
        else:
            segs.append([k, i, i + 1])

    # optional overscan on space (only where the neighbour is earth)
    if args.overscan:
        for idx, s in enumerate(segs):
            if s[0] != "space":
                continue
            lo = max(0, s[1] - args.overscan)
            hi = min(na, s[2] + args.overscan)
            s[1], s[2] = lo, hi
        # re-merge / clip overlaps
        merged: list[list] = []
        for s in segs:
            if merged and merged[-1][0] == s[0]:
                merged[-1][2] = max(merged[-1][2], s[2])
            else:
                merged.append(list(s))
        segs = merged
    # ensure full coverage, no gaps
    segs[0][1] = 0
    segs[-1][2] = na
    for i in range(len(segs) - 1):
        segs[i][2] = segs[i + 1][1]

    # ---- absorb slivers ----------------------------------------------------
    # A handful of leftover frames on the wrong side of a boundary would make the
    # renderer switch source twice within ~0.2s: a visible width/framing flash.
    # Merge them into a disc-1 neighbour (earth/transition), which is the safe
    # side of any boundary, else into the longer neighbour.
    def src_of(kk):
        return "disc1" if kk in ("earth", "transition") else "disc2"

    if args.min_sliver > 1:
        absorbed = 0
        changed = True
        while changed and len(segs) > 1:
            changed = False
            for i, (kk, aa, bb) in enumerate(segs):
                if bb - aa >= args.min_sliver:
                    continue
                left = segs[i - 1] if i > 0 else None
                right = segs[i + 1] if i + 1 < len(segs) else None
                target = None
                if left and src_of(left[0]) == "disc1":
                    target = i - 1
                elif right and src_of(right[0]) == "disc1":
                    target = i + 1
                elif left and right:
                    target = i - 1 if (left[2] - left[1]) >= (right[2] - right[1]) else i + 1
                elif left:
                    target = i - 1
                elif right:
                    target = i + 1
                if target is None:
                    break
                if target < i:
                    segs[target][2] = bb
                else:
                    segs[target][1] = aa
                segs.pop(i)
                absorbed += 1
                changed = True
                break
        if absorbed:
            print(f"absorbed {absorbed} sliver segment(s) shorter than {args.min_sliver} frames")

    # ---- source / filter per segment --------------------------------------
    shots = set()
    if args.shots_a and Path(args.shots_a).exists():
        shots = set(load(args.shots_a)["cuts"])

    out_segs = []
    soft = []
    for n, (k, a, b) in enumerate(segs):
        if k == "space":
            src = "disc2" if args.strategy == "two-source" else "disc1"
            action = "passthrough" if args.strategy == "two-source" else "crop143"
        elif k == "transition":
            src = "disc1"          # bleed preserved, wide, never cropped
            action = "passthrough"
        else:
            src = "disc1"
            action = "passthrough"

        is_cut = True
        if shots and a != 0:
            is_cut = any(abs(a - c) <= args.cut_tol for c in shots)
        if not is_cut:
            soft.append(a)
        out_segs.append({
            "id": n,
            "kind": k,
            "start_frame": a,
            "end_frame": b - 1,
            "frames": b - a,
            "start_tc": tc(a, fps),
            "end_tc": tc(b, fps),
            "seconds": round((b - a) / fps, 3),
            "source": src,
            "action": action,
            "boundary_is_hard_cut": is_cut,
        })

    edl = {
        "fps": fps,
        "frames": na,
        "strategy": args.strategy,
        "sources": {
            "disc1": A["input"],
            "disc2": B["input"],
        },
        "geometry": {
            "canvas": [A["src_width"], A["src_height"]],
            "crop143": crop143 or {
                "w": 2 * round(A["src_height"] * 1.43 / 2),
                "h": A["src_height"],
                "x": (A["src_width"] - 2 * round(A["src_height"] * 1.43 / 2)) // 2,
                "y": 0,
                "note": "1.43 formula -- RUN phm_verify.py and pass --verify for the "
                        "measured rectangle; real discs are not always 3088",
            },
        },
        "stats": {
            "segments": len(out_segs),
            "space_frames": sum(s["frames"] for s in out_segs if s["kind"] == "space"),
            "earth_frames": sum(s["frames"] for s in out_segs if s["kind"] == "earth"),
            "transition_frames": sum(s["frames"] for s in out_segs if s["kind"] == "transition"),
            "a_b_disagreement_frames": disagree,
            "soft_boundaries": soft,
            "overrides_applied": applied,
        },
        "segments": out_segs,
    }
    edl["stats"]["space_minutes"] = round(edl["stats"]["space_frames"] / fps / 60, 2)
    edl["stats"]["earth_minutes"] = round(edl["stats"]["earth_frames"] / fps / 60, 2)
    edl["stats"]["transition_seconds"] = round(edl["stats"]["transition_frames"] / fps, 2)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(edl, indent=2))

    # CSV twin, for spreadsheet / human review
    csv_path = Path(args.out).with_suffix(".csv")
    with open(csv_path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "kind", "source", "action", "start_frame", "end_frame",
                    "frames", "start_tc", "end_tc", "seconds", "hard_cut"])
        for s in out_segs:
            w.writerow([s["id"], s["kind"], s["source"], s["action"], s["start_frame"],
                        s["end_frame"], s["frames"], s["start_tc"], s["end_tc"],
                        s["seconds"], s["boundary_is_hard_cut"]])

    st = edl["stats"]
    print(f"EDL: {st['segments']} segments  space={st['space_minutes']} min  "
          f"earth={st['earth_minutes']} min  "
          f"transitions={st['transition_seconds']} s  strategy={args.strategy}")
    if disagree:
        print(f"  WARNING: discs disagree on space/earth for {disagree} frames "
              f"({disagree/fps:.2f}s) -- inspect before rendering")
    if soft:
        print(f"  WARNING: {len(soft)} boundary/boundaries not on a hard cut "
              f"(matte-leak dissolve?): frames {soft[:12]}")
    if applied:
        print(f"  {len(applied)} manual override(s) applied")
    print(f"  -> {args.out}\n  -> {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
