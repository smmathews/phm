# Project Hail Mary — "max-image" hybrid fan edit

These are LLM-written development notes. They record experiments and hypotheses,
not independently verified instructions. Only the actual cut timings were
checked by a human. Start with [the published v2 timings](timings.md) and the
[rebuild guide](README.md) if you just want to make the cut.

---

## 1. What you actually own

You have the **Amazon Exclusive SteelBook** (Oct 13 2026). It contains three discs:

| disc | contents | space scenes | earth scenes |
|------|----------|--------------|--------------|
| **D1** | 4K UHD, the standard presentation | **1.78:1** (fills 3840×2160) | **2.39:1** letterboxed |
| **D2** | 4K UHD, the 1.43:1 presentation | **1.43:1** (3088×2160, pillarboxed) | **2.39:1** *windowboxed* |
| D3 | 1080p Blu-ray + extras | 1.78:1 | 2.39:1 |

Sources: [blu-ray.com SteelBook listing](https://www.blu-ray.com/movies/Project-Hail-Mary-4K-Blu-ray/414786/),
[standard 4K listing](https://www.blu-ray.com/movies/Project-Hail-Mary-4K-Blu-ray/410570/),
[VAR title list](https://videofileblog.com/2022/08/31/imax-variable-aspect-ratio-movies/),
[Blu-ray Authority review](https://blurayauthority.com/4k/project-hail-mary-steelbook-4k/),
[side-by-side disc comparison](https://www.youtube.com/watch?v=AkiXOV4OgC4).

### Three things that change the brief

**1. Earth is 2.39:1 on *both* discs.** There is no 16:9 Earth footage anywhere.
"A scene on Earth → use the 16:9 video" therefore means *use D1's full-width 2.39
image*, not a 1.78 image. Every review confirms this: the film's design is tall
space / scope Earth. This is also why D2's Earth shots look like a "postage stamp":
they are windowboxed (bars left *and* right *and* top *and* bottom).

**2. The two space presentations have the same image height.** D2's image is
3088 pixels wide on the same 3840×2160 canvas. The narrower image suggested a
center crop; comparison on the actual rips disproved that hypothesis (see §2).

| on a 3840×2160 canvas | image | area | share of screen |
|---|---|---|---|
| D1 space (1.78) | 3840×2160 | 8.29 MP | 100% |
| D2 space (1.43) | 3088×2160 | 6.67 MP | 80% width |
| D1 earth (2.39) | 3840×1607 | 6.17 MP | 74% height |
| D2 earth (2.39 windowboxed) | 3088×1292 | 3.99 MP | 60% height |

**3. So the real win of the hybrid is on Earth, not in space.** Earth from D1 is
**+55% image area** versus D2. Space from D2 is the 1.43 look at no quality cost.
That, plus transition handling (§3), is what makes this edit worth rendering.

---

## 2. DECIDED: canvas and the two states

**Decision (confirmed after an A/B viewing on the actual TV).**

> Space should look **exactly as it does on D2**. Earth should look **exactly as it
does on D1**. No per-shot exceptions, no re-framing.

So: canvas 16:9 / 3840×2160; space = D2's 1.43 pillarboxed; earth = D1's 2.39 at
full width; transitions from D1 (see §3). Uniform, one width in space, one width
on Earth.

That answers the original five constraints directly:

| # | constraint | how it is met |
|---|---|---|
| 1 | minimise wasted space | no bars added beyond the minimum the sources require |
| 2 | don't throw away information | nothing cropped on Earth; space keeps D2's framing intact |
| 3 | 1.43 space, no top/bottom bars | 3088×2160 in a 3840×2160 canvas — full height |
| 4 | 2.39 earth, no side bars | 3840×1608 — full width |
| 5 | only the bleed is sacrificed | see §3: it is actually preserved, at zero cost |

### Why the edit needs both discs

The results reported by the tools on the original rips:

* the discs are frame-aligned (cross-correlation peaks at lag 0), and both are
  225,177 frames;
* but at every sampled space frame, D1's central 1.43 window and D2's 1.43 image
  do **not** match: NCC ~0.67 at identity, rising only to ~0.81 when both are
  blurred to 48px wide, and no single scale/x/y transform fits every shot
  (best-fit scale 1.13 on one frame, 1.29 on another).

**So the two discs are two different framings, not a crop pair.** D2's space is
not reproducible from D1 at all. Consequences:

1. `--strategy one-source` is impossible → the render is **two-source**, which is
   what `phm_verify.py` correctly decided on its own.
2. The "19.6% of width discarded" framing was arithmetic on the container sizes,
   not on the content. The real reason to prefer D2 in space is composition, and
   it is only available from D2 — which is the whole justification for this edit.
3. A source switch between D1's transition frames and D2's space also changes
   framing, not just matte. That is why transitions must end on a hard cut.

### The trade that was accepted

Recorded because it is the single largest thing the edit gives up, and it was
chosen with eyes open:

Container arithmetic: the 1.43 image is **752 px narrower** than the 1.78 image
(3088 vs 3840 at the same 2160 height) and covers **80.4%** of a 16:9 frame rather
than 100%. (What that means *content-wise* is corrected above: it is a different
framing, not a cropped copy.)

| presentation | avg screen used |
|---|---|
| D1 untouched (1.78 / 2.39) | 93.9% |
| **chosen (1.43 / 2.39)** | **79.0%** |
| D2 untouched (1.43 / window) | 72.7% |

The decisive fact: on a 16:9 TV the 1.43 and 1.78 space images are the **same
physical height**, and the earth→space height jump (+34% on a 65") is identical in
both. So no immersion is gained or lost either way — the only variable is
composition, and the tighter frame was preferred.

Any attempt to reach 100% on Earth would mean cropping 2.39 → 1.78, discarding 25%
of the width. Bars in one axis are unavoidable.

---

## 3. Editorial policy (frame-based, human-confirmed)

| segment kind | source | treatment | rationale |
|---|---|---|---|
| `space` | **D2** | 1.43, pillarboxed | this framing is only available on D2 |
| `earth` | **D1** | passthrough, full width | +55% area vs D2 |
| `transition` | **D1** | passthrough, **uncropped** | see below |

### Why transitions come from D1 — geometry, not taste

The film bleeds picture into the matte during ratio changes. Two independent
reasons put every transition on D1:

**1. Only D1 has the pixels.** A transition is a matte animation at *constant
image width*. The Earth state needs 3840 px of width and full height, and only D1
supplies 3840×2160. Animating at D2's 3088 width would leave the incoming Earth
shot 20% too narrow, forcing an upscale or a width jump *after* the dissolve.
Keeping the transition at width 3840 means the single width change in the whole
edit lands at the next hard cut inside space, where the eye expects a cut.

**2. The bleed is quieter.** The leak band is the distance the matte travels:

| source | matte travel | leak band |
|---|---|---|
| D1 (1.78 → 2.39) | 0 → 276 px | **276 px** |
| D2 (1.43 → 2.39) | 0 → 434 px | **434 px** (+57%) |

Same effect, 57% louder on D2, on a picture that is already 24% narrower.

### What actually gets thrown away

Under this policy: **nothing.** The bleed is not cropped — it stays exactly where
the film put it, in the top/bottom bar region while the matte closes. We simply
do not get to see it in a tall frame, and it costs no extra screen area. So the
transition is strictly more information at zero waste, which beats the
"acceptable sacrifice" the brief allows for.

If a hard two-state look is preferred (no bleed at all), the bar region has to be
masked to black, which is a deliberate creative subtraction and will read as the
bleed snapping to black mid-dissolve. Not recommended; the knob exists
(`phm_edl.py` could emit a `mask` action) but the default keeps the bleed.

### Human in the loop

`phm_bars.py` measures matte geometry, but it deliberately **cannot** decide where
a leak begins: during a leak the bar isn't black, so a strict detector reads those
frames as "space". That's by design — `phm_review.py` turns each boundary into
evidence a human can judge in seconds, and you edit a CSV:

```
work/review/bnd_007_f41234.png   3×3 contact sheet, −3s..+3s
work/review/bnd_007_f41234.txt   per-frame trace: matte px, band luma, LEAK/RAMP flags
work/review/overrides.draft.csv  one pre-filled row per boundary  ← edit this
```

The traces help narrow down where the matte starts moving or stops leaking.
The reviewer checks the relevant frames and uses the overrides to correct source
choices and boundaries. Short Earth inserts can also be missed by the detector;
the v2 cut list restores three around 02:18.

---

## 4. Pipeline

```
Phase 0  rip            MakeMKV, D1 and D2, keep Dolby Vision
Phase 1  measure        phm_bars  (×2)      matte geometry, frame-accurate
Phase 2  cuts           phm_shots (×2)      hard cuts, to validate switch points
Phase 3  verify         phm_verify          timeline identity + "is 1.43 a pure crop?"
Phase 4  review         phm_review          contact sheets + trace + draft overrides
         ── human edits overrides.csv ──
Phase 5  lock           phm_edl             edl.json + edl.csv  (the definitive timings)
Phase 6  render         phm_render          segment encode → concat copy → mux
Phase 7  QC             phm_check           invariant check on the finished file
```

```bash
# 1. measure (≈20 min/disc, 4K)
python3 tools/phm_bars.py -i D1.mkv -o work/D1.bars.json \
        --dump-bands work/D1.bands.npz --dump-states work/D1.states.npy
python3 tools/phm_bars.py -i D2.mkv -o work/D2.bars.json \
        --dump-bands work/D2.bands.npz --dump-states work/D2.states.npy

# 2. cuts (≈25 min/disc)
python3 tools/phm_shots.py -i D1.mkv -o work/D1.shots.json
python3 tools/phm_shots.py -i D2.mkv -o work/D2.shots.json

# 3. verify — decides one-source vs two-source
python3 tools/phm_verify.py --a D1.mkv --b D2.mkv \
        --a-bars work/D1.bars.json --b-bars work/D2.bars.json --json-out work/verify.json

# 4. review package
python3 tools/phm_review.py --a work/D1.bars.json --b work/D2.bars.json \
        --a-bands work/D1.bands.npz --b-bands work/D2.bands.npz \
        --a-mkv D1.mkv --b-mkv D2.mkv --out work/review --sheets
#    → edit work/review/overrides.draft.csv, save as work/overrides.csv

# 5. lock the EDL
python3 tools/phm_edl.py --a work/D1.bars.json --b work/D2.bars.json \
        --strategy auto --verify work/verify.json \
        --shots-a work/D1.shots.json \
        --overrides work/overrides.csv --out work/edl.json

# 6. render (resumable; time depends on hardware and settings)
python3 tools/phm_render.py --edl work/edl.json --out out/PHM-hybrid.mkv \
        --preset slow --crf 16 --run
```

`phm_verify.py` is the decision point, and `--strategy auto` consumes it. If it says
*"pure centre crop"* (NCC ≥ 0.985, zero offset) the EDL takes the 1.43 crop from
**D1** — a pixel copy with no resampling, geometrically identical to D2's framing,
with no cross-source alignment risk. Pass `--strategy two-source` instead if you
want D2's literal encode; both are lossless in geometry, so the only difference is
which encode's grain you inherit. If it says *"reframed"*, it switches to **D2** for space,
which is required here: the brief is "space looks exactly like D2", so a genuine
re-frame must be honoured rather than reproduced approximately.

The crop rectangle itself is taken from measurement, not from the 1.43 formula —
the formula already disagrees with reality by a pixel or two, and an odd width
breaks 4:2:0 chroma alignment. `phm_edl.py` derives it from the measured bar and
snaps to even.

---

## 5. The definitive timings

The human-reviewed release is [timings.csv](timings.csv) ([readable v2 cut
list](timings.md)). `work/edl.csv`, generated by the analysis pipeline above,
is a separate file with the intermediate EDL format. For example, these fixture
rows are frame-indexed (they are not movie timings):

```
id,kind,source,action,start_frame,end_frame,frames,start_tc,end_tc,seconds,hard_cut
0,space,disc1,crop143,0,143,144,00:00:00.000,00:00:06.000,6.0,True
1,earth,disc1,passthrough,144,287,144,00:00:06.000,00:00:12.000,6.0,True
```

Properties the toolchain enforces:

* segments tile the timeline exactly — no gaps, no overlaps, sum == source frames
* every boundary is either a real hard cut (`hard_cut=True`) or a human-approved
  transition window
* both discs are cross-checked frame-by-frame; disagreements are reported
  (`a_b_disagreement_frames`) instead of silently resolved
* a boundary that is *not* on a cut is printed as a warning, so you can go back to
  the review folder and look at it

---

## 6. Encode, HDR, audio

Two viable encodes; **benchmark before committing** (`tools/phm_bench.py`).

### MEASURED on the real disc (D2, 240 frames of dark space, VMAF vs source)

| encoder | level | VMAF | size / 10 s | full film | time |
|---|---|---|---|---|---|
| x265 | crf 16 | 93.43 | 69.8 MB | 68 GB | **95 h** |
| x265 | crf 18 | 92.23 | 51.5 MB | 50 GB | 82 h |
| NVENC | qp 16 | 92.67 | 97.2 MB | 95 GB | 2.6 h |
| NVENC | qp 17 | 91.49 | 77.4 MB | 71 GB | 2.2 h |
| NVENC | qp 18 | 90.80 | 67.6 MB | 62 GB | 2.2 h |
| NVENC | qp 20 | 89.08 | 46.6 MB | 46 GB | 2.3 h |

x265 on this box is 0.7–1.5 fps — 82–95 h, unusable. NVENC is mandatory.

Two things learned the hard way on this build:
* **`-rc vbr -cq N -b:v 0` silently does nothing** — every level produced byte-identical
  files. Use **`-rc constqp -qp N`**, which is verified to differentiate.
* **`-multipass fullres` is a no-op** (VMAF 90.8016 vs 90.7999) and costs nothing, but
  adds risk; leave it off.
* VMAF `log_path=D:\...` **breaks ffmpeg's filter parser** (drive-letter colon), which
  silently returned "n/a" for every measurement. Use a bare filename.

| | x265 CPU | NVENC (RTX 2060S / Turing) |
|---|---|---|
| quality per bit | best | ~x265 `veryfast`–`fast` |
| 156 min wall time | **6–14 h** (measured here: 4.4–10.2 fps) | **~1 h** |
| likely bitrate for parity | 35–45 Mbps | 55–80 Mbps |
| file size | ~45 GB | ~70–95 GB |
| dark-gradient banding | safe | **the risk on this title** |

Project Hail Mary is ~76% space: near-black gradients, stars, grain — exactly where
a fast encoder bands first. A generic benchmark on bright material proves nothing,
so `phm_bench.py` picks the longest space segment, the longest earth segment and a
transition out of the EDL, encodes each with both encoders through the *same*
filter chain, times them and scores VMAF against the source:

```bash
python3 tools/phm_bench.py --mkv d1.mkv --edl work/edl.json --out work/bench \
        --x265-crf 16,18 --nvenc-cq 16,18,20
```

Then look at the space clip's encodes with your own eyes — VMAF is weakest exactly
where banding lives.

### NVENC and HDR10 (important)

NVENC does **not** write the HDR10 mastering-display / MaxCLL SEI, and ffmpeg's
`hevc_metadata` bsf can only set VUI colour, not that SEI. Verified on this build.
`phm_render.py --encoder nvenc` therefore does an extra `mkvmerge` pass that writes
the metadata into the **Matroska Colour element** (`--colour-primaries`,
`--max-content-light`, `--max-luminance`, `--chromaticity-coordinates`, …), which
is what mpv/Kodi/madVR actually read. mkvmerge is required for that path; without
it HDR10 would still decode but without static metadata.

x265 writes the SEI itself, so no extra pass is needed there.

* **Audio:** stream-copied from D1 (TrueHD 7.1 + Atmos). Bit-perfect, zero drift,
  because the EDL preserves frame counts exactly.
* **Subtitles/chapters:** copied from D1. PGS subs are positioned inside the
  3840×2160 frame, so they stay centred under pillarboxing.
* **Dolby Vision:** the discs are DV profile 7 (dual-layer). A re-encode drops the
  enhancement layer, so:
  * *safe path* — ship HDR10 (above). Correct, universally playable.
  * *full path* — `dovi_tool -m 2 extract-rpu` (converts P7→P8.1), slice the RPU
    stream per EDL segment, concatenate in EDL order, `dovi_tool inject-rpu`.
    Per-frame RPUs follow the timeline, so reordering them is legal. Works the same
    after an NVENC encode; verify `dv_profile` survives and spot-check playback.

---

## 7. QC checklist

1. **`phm_check.py`** — the two hard invariants, verified on the finished file:
   no space frame has top/bottom bars, no earth frame has side bars. Bar widths
   are measured from the render itself, so the disc's exact letterbox height
   (1606/1607/1608) never has to be assumed. Exit code 1 on any violation.
2. `ffprobe -count_frames` on output == `edl.frames` (225,177 for v2).
3. Per segment, PSNR of output vs the expected source region ≥ 45 dB.
4. Extract frames at every boundary ±2 and eyeball the width pump / leak.
5. Full watch-through of the **proxy** (`--proxy`), not the master.
6. A/V sync at three points (opening, mid, end) — should be exact, audio is copied.
7. DV/HDR10 playback test on the actual display chain.

```bash
python3 tools/phm_check.py --edl work/edl.json --mkv out/PHM-hybrid.mkv --step 2
```

Typical pass:

```
space      picture fills  80.4% of width, 100.0% of height
earth      picture fills 100.0% of width,  74.4% of height
PASS: no space frame has top/bottom bars; no earth frame has side bars
```

---

## 8. Budget

Example estimates for an RTX 2060 Super workstation:

| item | value |
|---|---|
| rip per disc (BD-100 @ ~63 Mbps) | ~74 GB × 2 = **150 GB** |
| render segments | ~45–95 GB (encoder dependent) |
| concat copy (peak, transient) | another ~45–95 GB |
| final mux | ~45–95 GB (NVENC path stages one extra copy) |
| **peak disk needed** | **~400 GB** |
| analysis | ~20 min/disc (measured 187 fps @ 4K) |
| review (human) | ~15–30 min for ~200 boundaries |
| encode | ~1 h NVENC / 6–14 h x265, resumable |

Segments and the concat copy can be deleted after checking the final mux.

---

## 9. Open decisions

1. **Dolby Vision:** HDR10-only (fast, safe) or P8.1 RPU remux (preserves DV)?
   If DV is kept, the per-frame RPUs must be spliced **from the disc each segment
   actually came from** — D1's RPUs for earth/transition, D2's for space — or the
   space grade will drift away from "exactly as D2 looks".
2. **TV zoom / fill mode — hard gate.** If the display ever applies zoom-to-fill,
   a pillarboxed 1.43 image gets its top and bottom cropped, which deletes the
   entire reason for this edit. Must stay off (or "fit / original / dot-by-dot").
   The playback chain, client settings and TV/AVR checklist are in
   [PLAYBACK.md](PLAYBACK.md).

---

## 10. Validated so far

Synthetic fixtures reproduce both disc geometries, then the full chain runs:

* `phm_bars` recovered **all 7 ratio runs frame-exactly** on both fixtures
  (0 irregular frames), including a windowboxed-Earth disc.
* `phm_shots` found the true cuts (frames 144/288/432/720/1008/1152), no false
  positives.
* `phm_verify` correctly identified a pure centre crop (NCC 1.0000, PSNR 56 dB,
  shift 0,0) and would have flagged a reframe.
* `phm_review` found a 20-frame matte-leak transition and proposed frames 49–68
  (truth 48–68) — a one-frame miss, which is exactly the human's job.
* `phm_render` produced 144/144 frames; frame inspection confirms the 1.43 crop is
  applied to space, the leak is **preserved** on transition frames (band luma 35 vs
  source 37, not black), and Earth stays full-width.
