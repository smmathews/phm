# Project Hail Mary — the “both discs” cut list  ·  v2

A frame-exact map for rebuilding the film from the two 4K UHD discs: **1.43:1 space shots from
the Amazon SteelBook disc, 2.39:1 Earth shots from the standard disc.**

> **Revision (v2):** three Earth inserts around **02:18** were previously left on disc 2 and
> have been corrected to disc 1 — 580 frames / 24.2 s. Earth total went 38.09 → 38.49 min, and
> the segment count 35 → 41. If you used v1, replace those ranges:
> `02:18:12.210–02:18:13.500`, `02:18:18.750–02:18:19.500`, `02:18:20.930–02:18:43.080`.

## The two discs

| | disc 1 | disc 2 |
|---|---|---|
| release | standard 4K UHD (11 Aug 2026) | Amazon Exclusive SteelBook (13 Oct 2026) |
| space scenes | 1.78:1, fills the frame | **1.43:1**, pillarboxed (3088×2160) |
| Earth scenes | 2.39:1, full width | 2.39:1, windowboxed |
| audio | Dolby Atmos TrueHD 7.1 | Dolby Atmos TrueHD 7.1 |

Both are Dolby Vision Profile 7 (BL+EL+RPU), 225,177 frames at 23.976 fps (24000/1001), and
**frame-aligned to each other** — the cut list assumes that.

## Why this edit exists

If you own the SteelBook set you already have a 1.43:1 version — but watch the Earth scenes and
something is off. The picture sits inside black bars on **all four sides**: a small rectangle
floating in the middle of the screen.

That isn't a mastering error. To make the ratio changes read as “the picture grows taller” rather
than “the picture suddenly gets wider”, the SteelBook disc holds the image **width** fixed at the
1.43 width. A 2.39:1 Earth shot has no extra width to use, so the only thing it can do is shrink
to fit — leaving bars top and bottom *on top of* the bars left and right.

The term is **windowboxing**: letterboxed and pillarboxed at once. Colloquially, the
*postage-stamp effect*.

| scene | standard disc | SteelBook disc | this edit |
|---|---|---|---|
| **space** | 1.78 — fills 100% | 1.43 — **80%**, bars left/right | 1.43 — **80%**, bars left/right |
| **Earth** | 2.39 — **74%**, bars top/bottom | 2.39 — **48%**, bars **all four sides** | 2.39 — **74%**, bars top/bottom |

So on the SteelBook disc space fills 80% of a 16:9 screen and every cut to Earth drops to 48% —
the picture visibly shrinks to about half. This edit takes each scene from the disc where it was
mastered properly, so the picture always fills at least one dimension completely: bars on two
sides at most, never four. Earth ends up with ~55% more picture area.

## The result

| | duration | share |
|---|---|---|
| space — disc 2 (1.43) | 118.04 min | 75.4% |
| Earth — disc 1 (2.39) | 38.49 min | 24.6% |
| **total** | **156.53 min** | 225,177 frames |

## Cut list

40 switches. Times are `HH:MM:SS.mmm` at 23.976 fps; each row is “at this exact
frame, switch source”, and segment *n* runs to the frame before the next row.

| # | switch at | frame | cut TO |
|---:|---|---:|---|
| 1 | 00:07:08.845 | 10282 | **disc 1** — Earth (2.39) |
| 2 | 00:07:10.430 | 10320 | **disc 2** — space (1.43) |
| 3 | 00:07:11.931 | 10356 | **disc 1** — Earth (2.39) |
| 4 | 00:07:20.231 | 10555 | **disc 2** — space (1.43) |
| 5 | 00:07:22.734 | 10615 | **disc 1** — Earth (2.39) |
| 6 | 00:07:23.860 | 10642 | **disc 2** — space (1.43) |
| 7 | 00:07:28.865 | 10762 | **disc 1** — Earth (2.39) |
| 8 | 00:07:31.660 | 10829 | **disc 2** — space (1.43) |
| 9 | 00:07:35.830 | 10929 | **disc 1** — Earth (2.39) |
| 10 | 00:10:14.489 | 14733 | **disc 2** — space (1.43) |
| 11 | 00:11:00.410 | 15834 | **disc 1** — Earth (2.39) |
| 12 | 00:11:02.996 | 15896 | **disc 2** — space (1.43) |
| 13 | 00:11:11.838 | 16108 | **disc 1** — Earth (2.39) |
| 14 | 00:11:13.464 | 16147 | **disc 2** — space (1.43) |
| 15 | 00:12:04.515 | 17371 | **disc 1** — Earth (2.39) |
| 16 | 00:19:59.865 | 28768 | **disc 2** — space (1.43) |
| 17 | 00:20:59.967 | 30209 | **disc 1** — Earth (2.39) |
| 18 | 00:30:35.959 | 44019 | **disc 2** — space (1.43) |
| 19 | 00:30:54.561 | 44465 | **disc 1** — Earth (2.39) |
| 20 | 00:31:01.693 | 44636 | **disc 2** — space (1.43) |
| 21 | 00:42:35.303 | 61266 | **disc 1** — Earth (2.39) |
| 22 | 00:43:04.624 | 61969 | **disc 2** — space (1.43) |
| 23 | 01:14:33.302 | 107252 | **disc 1** — Earth (2.39) |
| 24 | 01:17:05.079 | 110891 | **disc 2** — space (1.43) |
| 25 | 01:25:31.209 | 123026 | **disc 1** — Earth (2.39) |
| 26 | 01:30:39.851 | 130426 | **disc 2** — space (1.43) |
| 27 | 01:42:33.814 | 147544 | **disc 1** — Earth (2.39) |
| 28 | 01:44:07.199 | 149783 | **disc 2** — space (1.43) |
| 29 | 01:55:42.018 | 166442 | **disc 1** — Earth (2.39) |
| 30 | 01:58:45.744 | 170847 | **disc 2** — space (1.43) |
| 31 | 02:10:20.688 | 187509 | **disc 1** — Earth (2.39) |
| 32 | 02:13:43.057 | 192361 | **disc 2** — space (1.43) |
| 33 | 02:18:12.201 | 198814 | **disc 1** — Earth (2.39) |
| 34 | 02:18:13.494 | 198845 | **disc 2** — space (1.43) |
| 35 | 02:18:18.749 | 198971 | **disc 1** — Earth (2.39) |
| 36 | 02:18:19.500 | 198989 | **disc 2** — space (1.43) |
| 37 | 02:18:20.918 | 199023 | **disc 1** — Earth (2.39) |
| 38 | 02:18:43.065 | 199554 | **disc 2** — space (1.43) |
| 39 | 02:25:57.082 | 209960 | **disc 1** — Earth (2.39) |
| 40 | 02:27:17.996 | 211900 | **disc 2** — space (1.43) |

## Full segment table

| # | disc | start | end | frames | sec |
|---:|---|---|---|---:|---:|
| 0 | 2 (1.43) | 00:00:00.000 | 00:07:08.845 | 10282 | 428.85 |
| 1 | 1 (16:9) | 00:07:08.845 | 00:07:10.430 | 38 | 1.58 |
| 2 | 2 (1.43) | 00:07:10.430 | 00:07:11.931 | 36 | 1.50 |
| 3 | 1 (16:9) | 00:07:11.931 | 00:07:20.231 | 199 | 8.30 |
| 4 | 2 (1.43) | 00:07:20.231 | 00:07:22.734 | 60 | 2.50 |
| 5 | 1 (16:9) | 00:07:22.734 | 00:07:23.860 | 27 | 1.13 |
| 6 | 2 (1.43) | 00:07:23.860 | 00:07:28.865 | 120 | 5.00 |
| 7 | 1 (16:9) | 00:07:28.865 | 00:07:31.660 | 67 | 2.79 |
| 8 | 2 (1.43) | 00:07:31.660 | 00:07:35.830 | 100 | 4.17 |
| 9 | 1 (16:9) | 00:07:35.830 | 00:10:14.489 | 3804 | 158.66 |
| 10 | 2 (1.43) | 00:10:14.489 | 00:11:00.410 | 1101 | 45.92 |
| 11 | 1 (16:9) | 00:11:00.410 | 00:11:02.996 | 62 | 2.59 |
| 12 | 2 (1.43) | 00:11:02.996 | 00:11:11.838 | 212 | 8.84 |
| 13 | 1 (16:9) | 00:11:11.838 | 00:11:13.464 | 39 | 1.63 |
| 14 | 2 (1.43) | 00:11:13.464 | 00:12:04.515 | 1224 | 51.05 |
| 15 | 1 (16:9) | 00:12:04.515 | 00:19:59.865 | 11397 | 475.35 |
| 16 | 2 (1.43) | 00:19:59.865 | 00:20:59.967 | 1441 | 60.10 |
| 17 | 1 (16:9) | 00:20:59.967 | 00:30:35.959 | 13810 | 575.99 |
| 18 | 2 (1.43) | 00:30:35.959 | 00:30:54.561 | 446 | 18.60 |
| 19 | 1 (16:9) | 00:30:54.561 | 00:31:01.693 | 171 | 7.13 |
| 20 | 2 (1.43) | 00:31:01.693 | 00:42:35.303 | 16630 | 693.61 |
| 21 | 1 (16:9) | 00:42:35.303 | 00:43:04.624 | 703 | 29.32 |
| 22 | 2 (1.43) | 00:43:04.624 | 01:14:33.302 | 45283 | 1888.68 |
| 23 | 1 (16:9) | 01:14:33.302 | 01:17:05.079 | 3639 | 151.78 |
| 24 | 2 (1.43) | 01:17:05.079 | 01:25:31.209 | 12135 | 506.13 |
| 25 | 1 (16:9) | 01:25:31.209 | 01:30:39.851 | 7400 | 308.64 |
| 26 | 2 (1.43) | 01:30:39.851 | 01:42:33.814 | 17118 | 713.96 |
| 27 | 1 (16:9) | 01:42:33.814 | 01:44:07.199 | 2239 | 93.38 |
| 28 | 2 (1.43) | 01:44:07.199 | 01:55:42.018 | 16659 | 694.82 |
| 29 | 1 (16:9) | 01:55:42.018 | 01:58:45.744 | 4405 | 183.73 |
| 30 | 2 (1.43) | 01:58:45.744 | 02:10:20.688 | 16662 | 694.94 |
| 31 | 1 (16:9) | 02:10:20.688 | 02:13:43.057 | 4852 | 202.37 |
| 32 | 2 (1.43) | 02:13:43.057 | 02:18:12.201 | 6453 | 269.14 |
| 33 | 1 (16:9) | 02:18:12.201 | 02:18:13.494 | 31 | 1.29 |
| 34 | 2 (1.43) | 02:18:13.494 | 02:18:18.749 | 126 | 5.26 |
| 35 | 1 (16:9) | 02:18:18.749 | 02:18:19.500 | 18 | 0.75 |
| 36 | 2 (1.43) | 02:18:19.500 | 02:18:20.918 | 34 | 1.42 |
| 37 | 1 (16:9) | 02:18:20.918 | 02:18:43.065 | 531 | 22.15 |
| 38 | 2 (1.43) | 02:18:43.065 | 02:25:57.082 | 10406 | 434.02 |
| 39 | 1 (16:9) | 02:25:57.082 | 02:27:17.996 | 1940 | 80.91 |
| 40 | 2 (1.43) | 02:27:17.996 | 02:36:31.757 | 13277 | 553.76 |

## Notes if you rebuild this

1. **The discs are not crops of each other.** Matched-frame cross-correlation is ~0.7 and no
   single scale/offset maps one onto the other. You cannot fake disc 2 by cropping disc 1.
2. **Audio:** keep disc 1's audio for the whole film. Both Atmos tracks are frame-identical, and
   one source means no clicks at cuts.
3. **Transitions:** some ratio changes bleed picture into the matte. Those frames sit on one
   disc's framing — never split a bleed across both sources.
4. **Verify alignment first.** If the two rips aren't frame-identical in length, every cut after
   the drift point is wrong.
5. Frame numbers come from measuring per-frame matte geometry on both discs, then hand-correcting
   the boundaries by eye at frame resolution.

## Caveat

Derived from my own copies of the two retail discs. Runtimes and frame alignment may differ on
other editions or regions — check the first few cuts before committing to a full render.
