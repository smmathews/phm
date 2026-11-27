# PLAYBACK — watching the hybrid on the TV

LLM-written notes on one playback setup: a **Pi 4 Plex server** and a
**Pi 5 LibreELEC/Kodi client**. Verify these suggestions against your own
hardware and software. Only the actual cut timings were human-verified.

The Pi 5 setup is for HDR10, not Dolby Vision output; see §14.

---

## 0. Example installation

| role | device | notes |
|---|---|---|
| Media server | Raspberry Pi 4 | Plex and a read-only SMB share |
| Client | Raspberry Pi 5 | LibreELEC / Kodi, connected to the TV by HDMI |
| Display | Sony XBR-49X900F | 4K HDR; HDMI Enhanced; ARC but no eARC |

---

## 1. The chain

```
Pi 4  (Plex server, USB 3 SSD)
   │  gigabit Ethernet
   ▼
Pi 5  (LibreELEC + Kodi, hardware HEVC 10-bit decode)
   │  HDMI 2.0
   ▼
TV  (or AVR ──► TV)
```

The Pi 4 does **no decoding**. It serves the file; the Pi 5 decodes it. That is
the whole trick: a 70 GB 4K HDR remux is trivial for gigabit Ethernet and
impossible for the Pi 4 to transcode.

---

## 2. Why Direct Play is mandatory

`out/PHM-hybrid.mkv` is approximately:

| property | value |
|---|---|
| canvas | 3840 × 2160, 23.976 fps |
| video | HEVC Main10, 10-bit, HDR10 (BT.2020 / PQ) |
| bitrate | ~45–80 Mbps average, peaks above 100 Mbps |
| audio | TrueHD 7.1 + Atmos, stream-copied from D1 |
| subtitles | PGS, positioned inside the 3840 × 2160 frame |
| duration | ~156 min, 225,177 frames for v2 |

The Pi 4 has no 4K HEVC encoder (only 1080p H.264), Plex has no usable
hardware-transcode path on it, and software 4K HEVC is far below real time. One
transcode trigger — unsupported audio, PGS burn-in, a client quality setting —
and playback will buffer or fail.

**Direct Play is not a quality preference here. It is the only workable mode.**

Triggers to eliminate:

- client cannot decode HEVC Main10 / HDR10;
- client cannot pass TrueHD, so Plex transcodes audio (and some clients then
  force a video transcode if subtitles are on);
- PGS subtitles burned into the video;
- client quality set below the file bitrate;
- a TV app reporting a profile the server does not like.

---

## 3. What LibreELEC and Kodi are

- **Kodi** is a media player with its own library UI. It reads files from a USB
  drive, an SMB/NFS share, or add-ons, and decodes them on the device.
- **LibreELEC** is a minimal Linux distribution that boots straight into Kodi.
  Flash it to a microSD, connect HDMI and Ethernet, and the Pi 5 is a dedicated
  media player. No desktop, no browser, no Plex app.

It is **not** a Plex server replacement. The Pi 4 keeps that role. Kodi can use
the Plex library through PlexKodiConnect, or simply read the same media folder
over SMB/NFS. Either way, Kodi plays the file natively.

For a one-off screening, you can also copy the file to a USB 3 SSD and plug it
straight into the Pi 5. Kodi plays it locally with no network involved.

---

## 4. Why the Pi 5 fits this file

| Pi 5 capability | what it means here |
|---|---|
| 4Kp60 HEVC hardware decoder | direct-plays 3840 × 2160 HEVC Main10 |
| dual 4Kp60 HDMI with HDR | HDR10 output at 23.976, full 10/12-bit pipeline |
| HD audio passthrough | TrueHD/Atmos and DTS-HD to a capable AVR/soundbar |
| PGS subtitle rendering | no burn-in, no video transcode |
| gigabit Ethernet | handles 80–100 Mbps peaks |
| HDMI-CEC | TV remote can drive Kodi |
| fast A76 CPU | responsive library/UI; software-decodes H.264 1080p easily |

LibreELEC supports the Pi 5 from **LibreELEC 12 / Kodi 21** onward, with
8/10/12-bit HDR10/HLG output. Use the current stable Pi 5 (aarch64) image.

**Not supported:** Dolby Vision, HDR10+. Kodi on Linux cannot output either.
That is fine for the HDR10 path.

A 2 GB Pi 5 is sufficient for 4K playback. A 1 GB Pi 5 is not; use 2 GB or more.

---

## 5. Bill of materials

You already own the Pi 5 and the Pi 4. The rest is small:

| item | note |
|---|---|
| microSD, 16 GB+ | LibreELEC only; media stays on the Pi 4 |
| Raspberry Pi 27 W USB-C PSU (5 V / 5 A) | recommended; a 5 V / 3 A Pi 4 PSU works for HDMI + Ethernet only |
| Raspberry Pi 5 case with fan, or Active Cooler | the decoder is efficient; cooling is still recommended |
| micro-HDMI → HDMI cable, certified HDMI 2.0 | cheap HDMI 1.4 cables are a common cause of no 4K/HDR |
| Ethernet cable | wire both Pis to the same gigabit switch/router |
| TV remote / CEC | or a USB keyboard/remote, or the Kodi remote app |

No Plex Pass is needed for local Direct Play.

---

## 6. Server side — the Pi 4

The Pi 4 needs to do two things: serve the file fast, and not sabotage the
playback by transcoding.

1. **Keep the media on USB 3.** A USB 3 SSD (or a fast USB 3 HDD) is fine. Avoid
   USB 2.0 and avoid the microSD card for media.
2. **Wire the Pi 4 to gigabit Ethernet.** 4K remux peaks can exceed 100 Mbps;
   Wi-Fi is not worth the debugging.
3. **Share the media directory over SMB or NFS.** Kodi needs a filesystem view,
   not the Plex API, for the simplest setup. See the SMB example below.
4. **Disable Plex's CPU-heavy library jobs for the 4K library:** video preview
   thumbnails, chapter thumbnails and credit detection. They are not playback,
   but they will make the Pi 4 miserable while you are trying to watch.
5. **Do not use Plex "Optimize" on the Pi.** It is a transcode. If you want a
   1080p SDR sidecar for other displays, make it on the RTX box.
6. **Keep the 4K film in a separate "4K" Plex library.** That stops other
   clients from accidentally requesting a 4K transcode and makes it obvious
   which items are direct-play-only.
7. **Verify the streams before the first watch.** See "Verify the streams"
   below.

### Verify the streams

```bash
ffprobe -v error -select_streams v:0 \
  -show_entries stream=codec_name,profile,width,height,pix_fmt,color_transfer,color_primaries,avg_frame_rate \
  -of default=nw=1 out/PHM-hybrid.mkv
mkvmerge -i out/PHM-hybrid.mkv
```

Expect `hevc`, `Main 10`, `3840x2160`, `yuv420p10le`, `smpte2084`,
`bt2020`, `24000/1001`.

### SMB share example

On Raspberry Pi OS:

```bash
sudo apt install samba
sudo smbpasswd -a plex
```

Minimal `/etc/samba/smb.conf` addition:

```ini
[media]
   path = /mnt/media
   valid users = plex
   read only = yes
   browseable = yes
```

Then `sudo systemctl restart smbd`. Make sure the `plex` user can read
`/mnt/media`. The Kodi path will be something like
`smb://192.168.1.50/media/PHM-hybrid.mkv`.

### If you use the TV's Plex app instead

The Pi 5 + Kodi path avoids the TV app's usual limits: 100 Mbps Ethernet,
TrueHD transcode, and PGS burn-in. If you still want to try the TV app:

- Plex client: **Direct Play on**, quality **Original/Maximum**, auto-adjust
  **off**.
- Select the **EAC3/AC3** audio track (§10), not TrueHD.
- Use **SRT** subtitles if PGS forces a video transcode.
- Check the Plex dashboard: it must say **Direct Play**, not Direct Stream or
  Transcode. If it transcodes, inspect the `MDE:` lines in the server log for
  the reason.

---

## 7. Client install — LibreELEC on the Pi 5

1. Download the **current LibreELEC Raspberry Pi 5 (aarch64)** image from
   <https://libreelec.tv/downloads/raspberry-pi/>. LibreELEC 12 or newer is
   required for Pi 5.
2. Flash it to the microSD with Raspberry Pi Imager or balenaEtcher.
3. Put the card in the Pi 5, connect HDMI to the TV/AVR, Ethernet, and power.
4. First boot resizes the partition and reboots. The Kodi setup wizard appears.
5. Set the GUI to **1920 × 1080 @ 60 Hz**. Do not run the Kodi desktop at 4K;
   let Kodi switch to 4K only during playback. The TV's scaler handles the GUI.
6. Optional: enable SSH in LibreELEC settings if you want to inspect logs.

The Pi 5's HDMI-CEC is enabled by default. The TV remote should drive Kodi; if
not, enable CEC in Kodi's settings and on the TV.

---

## 8. Kodi settings

Menu labels vary slightly between Kodi versions; the section names are stable.
Set **Settings level** to **Expert** (gear icon, bottom left) so the whitelist and
passthrough options are visible.

### Display and refresh rate

**Settings → System → Display**

- Resolution: **1920 × 1080 @ 60 Hz** (GUI).
- Whitelist these modes:
  - `3840 × 2160 @ 23.976`
  - `3840 × 2160 @ 24`
  - `3840 × 2160 @ 25 / 30 / 50 / 59.94 / 60` (optional)
  - `1920 × 1080 @ 23.976 / 24 / 50 / 59.94 / 60`
- Remove any `4096 × 2160` modes from the whitelist. They can produce side
  bars on 3840-wide content.

**Settings → Player → Videos**

- **Adjust display refresh rate:** `On start/stop`.
- **Sync playback to display:** `Off` unless you have a specific sync problem.
  Kodi's audio clock is normally correct; forcing sync can introduce dropped
  frames.
- **Allow hardware acceleration (V4L2):** on. On LibreELEC/Pi 5 this is the
  default and is what drives the HEVC decoder.

The film is 23.976 fps. If Kodi stays at 60 Hz, 3:2 pulldown adds cadence
judder to slow pans. If it outputs 24.000 Hz instead of 23.976, you get a
dropped frame about every 42 seconds. The refresh-rate switch plus the 23.976
whitelist entry is what prevents both.

### Audio

**Settings → System → Audio**

- **Audio output device:** HDMI.
- **Number of channels:** `7.1` if your AVR/soundbar is 7.1, `5.1` for 5.1,
  `3.1` for a 3.1 system, or `2.0` for TV speakers.
- **Output configuration:** `Best match`.
- **Allow passthrough:** on.
- Enable only the formats your audio chain actually supports:
  - Dolby Digital (AC3)
  - Dolby Digital Plus (E-AC3)
  - DTS
  - DTS-HD
  - TrueHD

If you enable TrueHD but the AVR/TV cannot decode it, you will get silence or
static. When in doubt, enable AC3/E-AC3 only, or turn passthrough off and let
Kodi decode to PCM.

**Connection order matters:**

| chain | TrueHD/Atmos | recommendation |
|---|---|---|
| Pi 5 → AVR → TV | yes, if AVR supports it | best; connect to the AVR, not the TV |
| Pi 5 → TV → ARC → soundbar/AVR | no | ARC cannot carry TrueHD/DTS-HD/Atmos; use AC3/EAC3 or connect the Pi 5 directly to the AVR |
| Pi 5 → TV speakers | no | set 2.0 and let Kodi downmix, or use EAC3 |

**Measured on this installation:** the Sony XBR-49X900F HDMI input reports
5.1 (`FL, FR, LFE, FC, BL, BR`) and accepts 5.1 LPCM, Dolby Digital, Dolby
Digital Plus and DTS. The TV has **ARC only on HDMI 3, not eARC**; its ARC and
optical outputs carry 2ch PCM, DD, DD+ or DTS — not TrueHD, DTS-HD or Atmos.
TrueHD 7.1 passthrough fails with "Unable to open the required number of
channels"; **keep "TrueHD capable receiver" disabled** and let Kodi decode
TrueHD to 5.1/3.1 PCM. The TV's ARC path will downmix PCM to stereo. For the
current 3.1 system, select the file's English AC3 5.1 track for a DD 5.1
bitstream over ARC, or connect the Pi 5 directly to the audio system if it has
HDMI inputs.

The actual speaker system is **3.1**. Set Kodi's **Number of channels** to
**3.1** (value 4) so Kodi downmixes 5.1/7.1 to 3.1 PCM itself; the current 5.1
setting also works because the TV/AVR downmixes. For the planned 7.1.2 upgrade,
connect the Pi 5/player directly to the new AVR, not through the TV's ARC; the
X900F cannot pass TrueHD/Atmos. Then set 7.1 and re-enable TrueHD/DTS-HD
passthrough.

### Subtitles

Kodi renders PGS natively. No burn-in, no video transcode.

- **Settings → Player → Videos → Subtitles:** enable subtitles and choose the
  preferred language.
- Select the PGS track from the subtitle menu during playback.
- If the film has forced/SDH subtitles, select that track manually; do not
  assume the forced flag will be honoured.
- If you prefer text subtitles, extract an SRT and place it next to the MKV
  with the same basename. Kodi will prefer it if configured to.

### Network source

**Settings → Services → SMB client** (or NFS client) → enable.

Then:

**Videos → Files → Add videos… → Browse → Add network location…**

- SMB: server `192.168.1.50`, share `media`, username/password as configured.
- NFS: `nfs://192.168.1.50:/srv/media` (adjust to your export).
- Set content type to **Movies** if you want Kodi to scrape metadata. For a
  single fan edit, "Local information only" is also fine; the film will still
  play.

### PlexKodiConnect (optional, if you want the Plex library)

PKC is installed from its own repository, not the official Kodi repository:

1. In Kodi, add the PKC source: **Settings → File manager → Add source**,
   enter `https://croneter.github.io:443/pkc-source`, and name it `pkc`.
2. **Add-ons → Install from zip file → pkc**, then install the PKC repository
   zip for your Kodi version (Kodi 21 Omega or newer; for Kodi 22 Piers use the
   Omega repo). Enable **Unknown sources** if prompted.
3. Install **PlexKodiConnect** from the PKC repository.
4. On first run, sign in to plex.tv and select the Pi 4 server and the 4K
   library.
5. When asked **Addon (Default)** or **Native (Direct Paths)**, choose
   **Native (Direct Paths)** if Kodi can already browse the SMB/NFS share. This
   is what makes Kodi read the file itself instead of asking Plex to stream or
   transcode it. If you are unsure, choose Addon paths and verify that playback
   is Direct Play; changing the mode later requires a Kodi database reset.
6. For Direct Paths, open **PKC settings → Sync options → Set network
   credentials for Direct Paths and direct play** and enter the SMB/NFS
   username and password. PKC needs a real password, not an empty one.
7. Confirm Kodi can browse the media share before expecting Direct Paths to
   work. If Kodi cannot see the share, Direct Paths will fail.

PKC gives you Plex artwork, metadata and watched state while Kodi does the
decoding. It is optional; a plain SMB source is simpler for one film.

---

## 9. TV and AVR settings

### Enable the full-bandwidth HDMI input

The exact name varies:

| brand | setting |
|---|---|
| LG | General → HDMI ULTRA HD Deep Color → On |
| Samsung | General → External Device Manager → Input Signal Plus → On |
| Sony | Channels & Inputs → HDMI signal format → Enhanced format |
| TCL / Hisense | Inputs → HDMI Mode → HDMI 2.0 / Enhanced |
| Panasonic | Setup → HDMI → HDMI Mode → Mode 2 / Enhanced |

Without this, the input may be limited to 8-bit/SDR and HDR will not trigger.

### Aspect ratio — the hard gate

The 1.43 space image is **pillarboxed inside a 3840 × 2160 frame**. The 2.39
Earth image is **letterboxed inside the same frame**. That is intentional.

- Set the TV to **Original / Just Scan / 16:9 / Fit to Screen / Dot by Dot**.
- Disable **Zoom**, **Cinema Zoom**, **Auto Wide**, and any "fill the screen"
  mode.
- If the TV zooms the 1.43 image, it crops the top and bottom and deletes the
  entire reason for this edit.

Expected result:

| content | bars |
|---|---|
| space (1.43) | black bars left and right |
| Earth (2.39) | black bars top and bottom |
| transition | the matte animates; do not mask or zoom it |

### Picture mode

Use the TV's most accurate mode — **Filmmaker**, **Movie**, **Cinema**, or
**Custom** — and disable motion interpolation ("TruMotion", "Motion Plus",
"Motionflow") for film. The hybrid is a reference-grade presentation; the TV's
"vivid" mode will not show it as intended.

On an OLED the bars are true black. On an LCD they may be dark grey; that is the
panel, not the file.

### XBR-49X900F specifics

- HDR10, HLG and **Dolby Vision** (DV via firmware 6.560+; streaming apps and
  HDMI inputs, not USB). No HDR10+.
- HDMI 2/3 support 4K/60 18 Gbps with "Enhanced format"; HDMI 3 is **ARC**,
  not eARC.
- HDMI inputs accept 5.1 LPCM, DD, DD+, DTS. ARC/optical output is 2ch PCM,
  DD, DD+, DTS. No TrueHD/DTS-HD/Atmos passthrough.
- The 49" panel is full-array local dimming, 10-bit, 120 Hz, but its HDR
  brightness is modest; DV's benefit over HDR10 may be subtle.

### If the TV is SDR — the 1080p sidecar

Kodi on Linux does not tone-map HDR to SDR.  On an SDR display the HDR master
looks washed out, so make the **1080p SDR H.264 sidecar** on the RTX box and
keep the HDR/DV master for the HDR TV.

The sidecar is deliberately **not** a blind tone map of the 4K master:

| content | source | why |
|---|---|---|
| Earth / 2.39 (about 25%) | the 1080p **Blu-ray** | it is already the SDR grade we are trying to match |
| space / 1.43 (about 75%) | **D2** 4K HDR, tone-mapped with libplacebo | there is no 1.43 SDR master |

The UHD discs are frame-aligned with the Blu-ray, so the Earth segments can be
taken from the Blu-ray at exactly the same timeline frames as the EDL.  That
is the Blu-ray's own SDR grade, not an approximation.  The 1.43 space has no
SDR equivalent, so it is tone-mapped from D2 using the Dolby Vision RPU.  Open
source DV rendering applies the RPU's **L1** dynamic metadata but not the
creative **L2 100-nit trim**; the space grade is therefore close to, but not
identical to, the Blu-ray's space grade.  `bt.2446a` measured closest to the
Blu-ray of the available libplacebo curves on a 34-frame sample.  If a shot's
grade still looks off, that is the L2 trim the open-source chain cannot apply;
Dolby's `cm_offline` is the only exact route, and it is not freely available.

```powershell
# one-time: use Gyan's "release full" build (libplacebo + Vulkan).
# The "release essentials" build has neither.
python tools/phm_sdr.py --edl work/published-v2.json `
    --bd rips/bd.mkv --disc2 rips/d2.mkv `
    --donor out/phm-v2-hdr10.mkv `
    --out out/phm-v2-1080p-sdr.mkv `
    --encoder nvenc --qp 18 --tonemap bt.2446a `
    --audio eng-ac3 --subs eng --chapters-from bd --run
```

The render is segment-mode and resumable; re-run the same command after an
interruption.  The NVENC encode is GPU-bound: on this box the full 156 minutes
took about 1.7 hours including the slow HDD-bound concat/mux.  For a quick
check, add `--start-seg 0 --end-seg 1 --max-frames 240` and a separate
`--out` name; the segment files are kept in `<out>.parts`, so the real run
skips whatever is already finished.

What you get:

| property | value |
|---|---|
| canvas | 1920 x 1080, 23.976 fps |
| video | H.264 High profile, 8-bit 4:2:0, BT.709, TV range |
| HDR metadata | none (no DV, no HDR10, no mastering-display SEI) |
| audio | English AC3 5.1, default; TrueHD/stereo with `--audio eng` |
| subtitles | the Blu-ray's 1080p English PGS tracks |
| chapters | the Blu-ray's chapters |
| bitrate | ~60 Mbps average at QP 18, file about 22 GB; QP 20–22 is smaller |

Useful options: `--audio eng` keeps all English tracks (TrueHD 7.1 + AC3 +
stereo; AC3 stays default), `--subs all` keeps every subtitle, `--deband` adds
a light libplacebo deband for 8-bit dark gradients, and `--encoder x264`
(CRF 17, slow) is the quality-max alternative to the default NVENC.  `--qp`
controls NVENC: 18 is high quality, 16 is near-lossless and 20 is smaller.
`--proxy` makes a 960x540 ultrafast file for a geometry/A-V check before
committing.

**Plex:** keep the 4K master in the 4K library and put the sidecar in the same
movie folder with a descriptive suffix, for example
`Project Hail Mary (2026) - 1080p SDR.mkv`, or give it its own "1080p"
library.  Plex will direct-play it: H.264 8-bit, AC3 5.1, PGS.  The video
track is flagged default, the AC3 track is default, and the PGS tracks are
not forced.

**QC before you trust it:**

1. `ffprobe` says `h264 / High / 1920x1080 / yuv420p / bt709 / 23.976`, and
   there is no DOVI configuration record.
2. Extract an Earth frame from the sidecar and the same frame from `bd.mkv`;
   PSNR should be ~40 dB (the difference is the H.264 re-encode).
3. Extract a space frame and check the 1.43 image is centred with true-black
   side bars (no lifted black).
4. Check A/V sync at the opening, midpoint and end.  Audio is stream-copied
   from the v2, so it should be exact.
5. Play it on the SDR display: the TV should show **SDR**, not HDR, and the
   image should not be washed out or dim.

---

## 10. Audio compatibility track (EAC3)

The render stream-copies D1's audio, normally TrueHD 7.1 + Atmos. That is the
best track for the Pi 5 + AVR and the Shield. It is not playable on most TV
apps, and it can trigger an audio transcode (or a video transcode, if
subtitles are on).

Add a **Dolby Digital Plus 5.1** compatibility track once. It costs under 1 GB
and removes most "Plex is transcoding" surprises.

The current `PHM-hybrid-DV.mkv` already has English AC3 5.1 tracks (streams 2
and 3), so this section is optional. Use the AC3 track only if you want AC3
passthrough; otherwise let Kodi decode TrueHD to 5.1 PCM (§8).

### First: does D1 already have one?

```bash
mkvmerge -i out/PHM-hybrid.mkv
ffprobe -v error -select_streams a \
  -show_entries stream=index,codec_name,channels,channel_layout:stream_tags=language,title \
  -of json out/PHM-hybrid.mkv
```

If there is already an English `ac3` or `eac3` 5.1 track, use it and skip the
rest of this section. Otherwise, pick the English TrueHD stream from the
`ffprobe` output and change `0:a:0` below if it is not the first audio stream.

### Otherwise: create and mux it

```bash
# 1) DD+ 5.1 from the first (TrueHD) audio stream
ffmpeg -v error -y -i out/PHM-hybrid.mkv \
  -map 0:a:0 -c:a eac3 -b:a 768k -ac 6 \
  -metadata:s:a:0 language=eng \
  -metadata:s:a:0 title="DD+ 5.1 compatibility" \
  out/PHM-hybrid.eac3

# 2) append it as a non-default track
mkvmerge -o out/PHM-hybrid-compat.mkv \
  out/PHM-hybrid.mkv \
  --language 0:eng \
  --track-name 0:"DD+ 5.1 compatibility" \
  --default-track 0:no \
  out/PHM-hybrid.eac3
```

The EAC3 track is **non-default**: the Pi 5 + AVR still gets TrueHD/Atmos by
default. On a TV app or a non-TrueHD client, select the EAC3 track manually.
Some clients remember the choice per title; others do not, so check the audio
menu when playback starts.

The compatibility track is lossy and has no Atmos objects. It is there for
compatibility, not for the main viewing.

If the target is TV speakers only, a stereo AAC track is an alternative:

```bash
ffmpeg -v error -y -i out/PHM-hybrid.mkv \
  -map 0:a:0 -c:a aac -b:a 256k -ac 2 \
  -metadata:s:a:0 language=eng \
  -metadata:s:a:0 title="Stereo compatibility" \
  out/PHM-hybrid.stereo.m4a
```

Mux it the same way with `mkvmerge`.

---

## 11. First-play test

Do this **before** committing to the full 156-minute render where possible.
`phm_render.py` writes segments to `<out>.parts/seg_*.mkv`; pick one space
segment, one Earth segment and one transition and play those first.

1. Start Kodi, open the file, and press **O** (or the info button) to show the
   player overlay. Confirm:
   - `3840x2160`
   - `HEVC` / `Main 10` / `10-bit`
   - `HDR10`
   - `23.976`
   - audio `TrueHD` or `E-AC3`, as selected
   - `0 dropped` after a few minutes
2. Confirm the TV shows its **HDR10** badge (not SDR).
3. Watch 5–10 minutes of a dark space scene. This is where banding and dropped
   frames show up first.
4. Watch an Earth scene. Confirm the top/bottom bars are present and the image
   fills the width.
5. Watch a transition. Confirm the matte leak plays and the image does not
   jump width mid-dissolve.
6. Pause, seek forward/back, resume. Confirm A/V sync and no long buffering.
7. Enable the PGS subtitles. Confirm they render in the right place and the
   video does not stutter (no burn-in).
8. Check the Pi 4: its CPU should be near idle during playback. If it is busy,
   something is transcoding.

If you're copying the render to another drive or server, wait for the
transfer to finish before testing playback.

---

## 12. QC checklist

| # | check | pass condition |
|---|---|---|
| 1 | `phm_check.py` | no space frame has top/bottom bars; no Earth frame has side bars |
| 2 | frame count | `ffprobe -count_frames` equals `edl.frames` (225,177 for v2) |
| 3 | video | HEVC Main10, 3840×2160, 23.976, HDR10 metadata present |
| 4 | HDR | TV shows HDR10; image is not washed out or dim |
| 5 | geometry | space = side bars only; Earth = top/bottom bars only |
| 6 | zoom | TV aspect is Original/Just Scan; no zoom/overscan |
| 7 | refresh | 23.976 Hz during playback; 0 dropped frames over 10 min |
| 8 | audio | AVR shows TrueHD/Atmos (or the selected EAC3); no Pi 4 transcode |
| 9 | subtitles | PGS renders correctly; no burn-in, no stutter |
| 10 | sync | A/V sync at opening, midpoint and end |
| 11 | seeking | pause/seek/resume work without a long rebuffer |
| 12 | network | Pi 4 and Pi 5 wired gigabit; no Wi-Fi in the path |

```bash
python3 tools/phm_check.py --edl work/edl.json --mkv out/PHM-hybrid.mkv --step 2
```

---

## 13. Troubleshooting

| symptom | likely cause | fix |
|---|---|---|
| continuous judder in slow pans | 60 Hz output for 23.976 content | enable "Adjust display refresh rate"; whitelist 23.976 |
| stutter every ~42 s | 24.000 Hz output for 23.976 content | whitelist 23.976, not 24.000; check the TV accepts 23.976 |
| TV shows SDR / washed out | HDMI input not enhanced, or Kodi not outputting HDR | enable Deep Color/Input Signal Plus/Enhanced; check `O` overlay; try a known HDR clip |
| HDR badge appears but picture is dim | TV's HDR picture mode | use Filmmaker/Movie/Cinema; check HDR brightness/contrast |
| no audio | passthrough enabled for a format the AVR/TV lacks | disable that format, or select the EAC3 track, or use PCM |
| TrueHD 7.1 video plays but audio fails | 5.1 HDMI sink cannot open 8 channels | disable TrueHD passthrough; Kodi decodes to 5.1 PCM, or select the AC3 5.1 track |
| audio drops/crackles | TrueHD bandwidth or cable | certified HDMI 2.0 cable; Pi 5 → AVR directly; try EAC3 |
| Kodi plays 1080p only | 4K modes not whitelisted, or HDMI input limited | whitelist 3840×2160 modes; enable enhanced HDMI; check cable |
| Plex says Transcode | audio or subtitle incompatibility, or quality setting | select EAC3; use SRT or Kodi; set Original quality; check `MDE:` logs |
| PGS subtitles stutter on a TV app | burn-in transcode | use the Pi 5/Kodi, or an SRT track |
| buffering | Wi-Fi, 100 Mbps port, or slow disk | wire both Pis; use USB 3 SSD; check switch and cable |
| full UHD file stops immediately while still copying | SMB read hits the incomplete file | wait for the transfer to finish; test a 10 s copy instead |
| `FilterOpen - avfilter_graph_config` in the log | benign deinterlace filter probe on progressive content | ignore if playback continues |
| Kodi cannot see the share | SMB/NFS not enabled or credentials | enable SMB client; check share path, user and firewall |
| Pi 5 reboots under load | underpowered PSU | use the 27 W USB-C PSU; remove high-power USB devices |
| CEC remote does nothing | CEC disabled | enable CEC in Kodi and on the TV; try a different HDMI port |
| 4K output is blank | HDMI 1.4 cable or non-enhanced input | certified HDMI 2.0 cable; enable enhanced HDMI on that port |

---

## 14. Dolby Vision, and when to use a different client

The Pi 5/Kodi path is **HDR10 only**. It does not output Dolby Vision or
HDR10+.

- If the final file is **HDR10-only**: the Pi 5 is the right client.
- If the final file has **DV P8.1** (RPU injected): Kodi on the Pi 5 ignores the
  DV metadata and plays the HDR10-compatible base layer. That is safe, but it
  is not Dolby Vision. The current `PHM-hybrid-DV.mkv` is DOVI profile 8, level
  6, RPU present, enhancement layer absent, base layer present, compatibility
  id 1. It has an HDR10-compatible base layer, so the Pi 5 plays it as HDR10.

The XBR-49X900F itself supports Dolby Vision via firmware 6.560+ for streaming
apps and HDMI inputs (not USB). External devices must support Sony's DV
implementation. The PS5 and the Pi 5/Kodi cannot output DV; a dedicated DV UHD
player (Panasonic UB820, Sony X700/X800M2) is required for DV discs.
- If the file were **DV-only (P5)**: the Pi 5 could not play it correctly.
  This project's P8.1 path is not DV-only.

If you decide Dolby Vision is required, use a DV-capable client:

| client | notes |
|---|---|
| **Nvidia Shield TV Pro (2019)** | HDR10 + DV (no HDR10+), TrueHD/Atmos + DTS-X, PGS, gigabit; the no-fuss Plex box |
| **Apple TV 4K + Infuse Pro** | DV/HDR10+, PGS; TrueHD and DTS decoded to LPCM (no Atmos/DTS:X metadata) |
| **Ugoos AM6B+ / Dune / Zidoo + CoreELEC** | DV P7 FEL and full audio passthrough; enthusiast setup |

Do not buy a DV box for this project unless you are actually shipping and
watching the DV P8.1 version. For the HDR10 path, the Pi 5 is the cheapest and
best-matched client.

---

## 15. Security

Keep media sharing on the local network. Give the playback client read-only
access to the media folder, not guest write access or access to configuration
files. Leave unused services (including Kodi's web remote) disabled. Don't post
real network settings, credentials, or Kodi configuration files in bug reports.

---

## 16. References

- LibreELEC Raspberry Pi 5 support:
  <https://libreelec.tv/2023/09/28/rpi5-support/>
- LibreELEC Raspberry Pi / HEVC and HDR support:
  <https://wiki.libreelec.tv/hardware/raspberry-pi>
- LibreELEC 4K/HDR configuration:
  <https://wiki.libreelec.tv/configuration/4k-hdr>
- Raspberry Pi 5 specifications (4Kp60 HEVC decoder, HDR HDMI):
  <https://www.raspberrypi.com/products/raspberry-pi-5/>
- Plex Direct Play / Direct Stream:
  <https://support.plex.tv/articles/200250387-streaming-media-direct-play-and-direct-stream/>
- Plex 4K direct-play guidance:
  <https://forums.plex.tv/t/info-plex-4k-transcoding-and-you-aka-the-rules-of-4k/378203>
- PlexKodiConnect:
  <https://github.com/croneter/PlexKodiConnect>
- Project geometry and edit decisions: [PLAN.md](PLAN.md)
- Toolchain and commands: [README.md](README.md)
- Sony XBR-49X900F specifications:
  <https://www.sony.com/electronics/support/televisions-projectors-lcd-tvs-android-/xbr-49x900f/specifications>
- Sony XBR-49X900F firmware / Dolby Vision update:
  <https://www.sony.com/electronics/support/televisions-projectors-lcd-tvs-android-/xbr-49x900f/downloads>
