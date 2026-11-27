# Project Hail Mary — the “both discs” cut

Rebuild the *Project Hail Mary* cut whose timings I shared on Reddit: **1.43:1
space shots from the Amazon SteelBook UHD**, **full-width 2.39:1 Earth shots
from the standard UHD**, and no source change halfway through an animated matte
transition. The two editions have different framings; one isn't a crop of the other.

> [!WARNING]
> The code and documentation in this repository were written entirely by an
> LLM. **Don't blindly trust them.** The only part I verified by hand was the
> actual cut timings. Read the scripts and commands, keep your original rips,
> and check the results before committing to a full render.

**Start with [the v2 cut list](timings.md) or [download the CSV](timings.csv).**
This is an unofficial fan-edit recipe, not a download of the movie. There are no
rips, clips, screenshots, or Dolby Vision metadata here. Supply your own rips
from discs you own; don't redistribute the movie or your finished cut.

## Use the published timings

The two main-feature MKVs must be uncropped **3840×2160**, at **24000/1001 fps**
with **225,177 video frames** each, starting on the same frame. A matching count
alone doesn't prove alignment. Check that disc 1 is the standard presentation
(full-frame space, letterboxed Earth) and disc 2 is the SteelBook IMAX
presentation (pillarboxed space, windowboxed Earth). Different masters, regions,
playlists, or files with added/removed frames may not line up.

Install **Python 3.10+** and a recent **FFmpeg** build with `ffmpeg`, `ffprobe`,
and the `libx265` encoder on `PATH`. No Python packages are required for the
basic build. The commands below work from the repository root on Linux/macOS
or Windows; on Windows, use `py -3` if that's how you launch Python.

```sh
git clone https://github.com/smmathews/phm.git
cd phm
python3 tools/phm_from_timings.py --disc1 "rips/d1.mkv" --disc2 "rips/d2.mkv" --out work/published-v2.json
```

Replace the paths with your own. The importer checks the source metadata and
counts video packets (normally one per frame in these MKV rips); add
`--count-frames` to decode and count actual frames instead. It writes a local
edit decision list (EDL) with your paths and all 41 segments. It doesn't crop,
re-detect, or move any cut points. CSV frame numbers are **zero-based**, and
`end_frame` is **inclusive**. The displayed `end_timecode` is the *next* frame's
time, not the last frame in the segment. Use frame numbers, not rounded times,
if you're doing the edit by hand.

### Preview first

```sh
python3 tools/phm_demo.py --edl work/published-v2.json --frame 10282 --before 3 --after 4 --out-edl work/preview.json
python3 tools/phm_render.py --edl work/preview.json --out out/preview.mkv --proxy --video-only --run
```

This makes a small silent HDR preview at the first switch. Compare the same
point on both rips to check that the action lines up. Repeat with later switch
points (e.g. `110891` and `198814`), using a **new output name** each time. If the
shots don't line up, don't run the full build using the published map.

### Render and check

```sh
python3 tools/phm_render.py --edl work/published-v2.json --out out/phm-v2-hdr10.mkv --preset slow --crf 16 --run
ffprobe -v error -select_streams v:0 -count_frames -show_entries stream=nb_read_frames -of default=nw=1 out/phm-v2-hdr10.mkv
```

The main render re-encodes video in **HDR10**, not Dolby Vision, and copies the
audio, subtitles and chapters from disc 1. It can take many hours and uses
substantial disk space for the rips, segments, concat and final mux. For a
compatible NVIDIA GPU, `--encoder nvenc --cq 18` is an alternative; have
**MKVToolNix** (`mkvmerge`) on `PATH` for HDR10 container metadata. To resume an
interrupted run, use the *same* EDL, inputs, encoder settings and output name.
Use a fresh output name and parts directory when changing any of those inputs
or settings, so the renderer doesn't reuse stale segments.

Check for **225,177 decoded frames**, verify the expected source at the switches,
and check A/V sync at the start, middle and end. Space should have black bars
on the sides only; Earth should have black bars top and bottom only. Watch the
matte transitions too. No automated check replaces looking at the cut yourself.

## How I made the cut

I used the scripts to measure the black bars frame by frame and flag likely
ratio changes. The tricky parts were animated mattes (where picture bleeds into
what looks like a black bar) and short Earth inserts inside longer space
sequences. Contact sheets and luma traces made those spots easier to find. I
reviewed the boundaries by eye at frame resolution and corrected them before
locking the cut list. V2 restores three Earth inserts around 02:18 (580 frames).

- [Process and experiment notes](PLAN.md): geometry, matte detection, hard cuts,
  the review workflow, and encoder experiments. This is a development record,
  not a prerequisite for using the published timings.
- [Playback notes](PLAYBACK.md): the Plex/Kodi setup, HDR and audio compatibility,
  and optional SDR notes.
- To repeat the analysis, install NumPy (`python3 -m pip install numpy`, preferably
  in a virtual environment); `phm_timeline.py` and `phm_sheets.py` also use Pillow.
  The commands are in [the pipeline notes](PLAN.md#4-pipeline). To try the tools
  without either disc, generate synthetic media with `bash tools/make_testmedia.sh`
  or `bash tools/make_transition_fixture.sh` (Bash and FFmpeg required).
- Run `python3 -m unittest discover -s tests` to check the CSV import and test a
  synthetic render. Those tests do not verify playback or the retail discs.

Keep all local media and generated files in `rips/`, `work/`, or `out/`. These
folders are ignored by Git. If reporting a problem, share the tool version,
which edition you used, frame numbers and relevant error text—not movie media.
