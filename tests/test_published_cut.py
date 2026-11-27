"""Run from the repository root: python3 -m unittest discover -s tests."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import phm_from_timings as timings

ROOT = Path(__file__).resolve().parents[1]


class PublishedCutTests(unittest.TestCase):
    def test_published_map(self):
        segments = timings.read_segments(timings.PUBLISHED)
        self.assertEqual(len(segments), 41)
        self.assertEqual(sum(s["frames"] for s in segments), 225_177)
        self.assertEqual(segments[0]["source"], "disc2")
        self.assertEqual(segments[1]["start_frame"], 10282)
        self.assertEqual(segments[1]["source"], "disc1")
        inserts = [(s["start_frame"], s["end_frame"]) for s in segments[33:38:2]]
        self.assertEqual(inserts, [(198814, 198844), (198971, 198988), (199023, 199553)])
        self.assertTrue(all(s["action"] == "passthrough" for s in segments))

    def test_rejects_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.csv"
            text = timings.PUBLISHED.read_text().replace(",10282,10319,", ",10283,10319,")
            path.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "contiguous"):
                timings.read_segments(path)

    @patch("tools.phm_from_timings.subprocess.run")
    def test_probe_count_modes(self, run):
        stream = {"codec_name": "hevc", "width": 3840, "height": 2160, "avg_frame_rate": "24000/1001",
                  "start_time": "0.000000", "nb_read_packets": "225177", "nb_read_frames": "225176"}
        run.return_value = subprocess.CompletedProcess([], 0, json.dumps({"streams": [stream]}), "")
        timings.check_rip(Path("disc.mkv"), False)
        self.assertIn("-count_packets", run.call_args.args[0])
        with self.assertRaisesRegex(ValueError, "225,176 decoded frames"):
            timings.check_rip(Path("disc.mkv"), True)
        self.assertIn("-count_frames", run.call_args.args[0])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not installed")
    def test_synthetic_render_switches_sources_at_expected_frames(self):
        encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True)
        if "libx265" not in encoders:
            self.skipTest("FFmpeg lacks libx265")
        with tempfile.TemporaryDirectory(prefix="phm test's ") as tmp:
            folder = Path(tmp)
            sources = {}
            for disc, base in (("disc1", 32), ("disc2", 128)):
                path = folder / f"{disc}.mkv"
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-f", "rawvideo", "-pixel_format", "gray", "-video_size", "64x36",
                     "-framerate", "24000/1001", "-i", "-", "-vf", "format=yuv420p", "-c:v", "ffv1", str(path)],
                    input=b"".join(bytes([base + 7*i]) * (64*36) for i in range(12)), check=True,
                )
                sources[disc] = str(path)
            spans = [("disc1", 0, 1), ("disc2", 1, 2), ("disc1", 2, 6), ("disc2", 6, 7), ("disc1", 7, 12)]
            segments = [dict(id=i, source=source, start_frame=start, end_frame=stop - 1, frames=stop - start,
                             action="passthrough", kind="earth" if source == "disc1" else "space")
                        for i, (source, start, stop) in enumerate(spans)]
            edl = {"fps": float(timings.FPS), "frames": 12, "sources": sources, "segments": segments,
                   "geometry": {"canvas": [64, 36], "crop143": {"w": 50, "h": 36, "x": 7, "y": 0}}}
            edl_file, output = folder / "edl.json", folder / "out.mkv"
            edl_file.write_text(json.dumps(edl), encoding="utf-8")
            render = [sys.executable, str(ROOT / "tools/phm_render.py"), "--edl", str(edl_file),
                      "--preset", "ultrafast", "--crf", "1", "--run", "--out"]
            rejected = subprocess.run(render + [sources["disc1"]], capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("must not overwrite an input", rejected.stderr)
            result = subprocess.run(render + [str(output)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            def sample(path):
                return subprocess.check_output(
                    ["ffmpeg", "-v", "error", "-i", path, "-vf", "crop=2:2:32:18,format=gray", "-fps_mode",
                     "passthrough", "-f", "rawvideo", "-"])[::4]

            values = {disc: sample(path) for disc, path in sources.items()}
            expected = b"".join(values[disc][start:stop] for disc, start, stop in spans)
            actual = sample(str(output))
            self.assertEqual(len(actual), len(expected))
            # Allow for re-encoding and limited/full-range conversion, but not a one-frame shift (7 levels).
            for i, (a, b) in enumerate(zip(actual, expected)):
                self.assertLessEqual(abs(a - b), 4, f"frame {i}: {a} vs {b}")


if __name__ == "__main__":
    unittest.main()
