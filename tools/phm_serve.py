#!/usr/bin/env python3
"""
phm_serve.py -- tiny local server for the A/B review viewer.

Why not `python -m http.server`?  Two reasons:
  * `http.server` has no Range support, so scrubbing a 300 MB MP4 is unreliable.
    This implements 206 Partial Content properly.
  * the viewer needs to SAVE your marks somewhere.  `POST /save` writes them
    straight to the overrides file the pipeline consumes.

Endpoints
    GET  /                 -> viewer.html
    GET  /marks.csv        -> the saved marks (empty if none)
    GET  /state.json       -> {"marks": path, "segments": n, "saved": iso8601}
    POST /save             -> body = CSV, written to --marks (+ timestamped backup)
    GET  /<file>           -> static file, with Range

Usage
    py -m pip install nothing-this-is-stdlib
    py D:\\PHM\\phm\\tools\\phm_serve.py --dir D:\\PHM\\viewer ^
        --marks D:\\PHM\\work\\overrides.csv --port 8080
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import re
import shutil
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(".")
MARKS = Path("overrides.csv")
LOCK = threading.Lock()
RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):  # quiet
        pass

    # ---------------------------------------------------------------- helpers
    def _headers(self, status, ctype, length, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _send_bytes(self, body: bytes, ctype="text/plain; charset=utf-8", status=200):
        self._headers(status, ctype, len(body))
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_file(self, path: Path):
        if not path.is_file():
            self._send_bytes(b"not found", status=404)
            return
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = RANGE_RE.match(rng)
            if m:
                s, e = m.group(1), m.group(2)
                if s:
                    start = int(s)
                    end = int(e) if e else size - 1
                elif e:                      # suffix range
                    start = max(0, size - int(e))
                    end = size - 1
                start = max(0, min(start, size - 1))
                end = max(start, min(end, size - 1))
                status = 206
        length = end - start + 1
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        extra = {"Content-Range": f"bytes {start}-{end}/{size}"} if status == 206 else {}
        self._headers(status, ctype, length, extra)
        if self.command == "HEAD":
            return
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(1 << 20, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                remaining -= len(chunk)

    # -------------------------------------------------------------------- GET
    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html", "/viewer.html"):
            self._send_file(ROOT / "viewer.html")
        elif p == "/marks.csv":
            if MARKS.is_file():
                self._send_bytes(MARKS.read_bytes(), "text/csv; charset=utf-8")
            else:
                self._send_bytes(b"", "text/csv; charset=utf-8", 204)
        elif p == "/state.json":
            meta = {
                "marks": str(MARKS),
                "exists": MARKS.is_file(),
                "saved": datetime.fromtimestamp(MARKS.stat().st_mtime).isoformat(timespec="seconds")
                if MARKS.is_file() else None,
            }
            self._send_bytes(json.dumps(meta).encode(), "application/json")
        else:
            rel = p.lstrip("/")
            target = (ROOT / rel).resolve()
            try:
                target.relative_to(ROOT.resolve())
            except ValueError:
                self._send_bytes(b"forbidden", status=403)
                return
            self._send_file(target)

    do_HEAD = do_GET

    # ------------------------------------------------------------------- POST
    def do_POST(self):
        if self.path.split("?")[0] != "/save":
            self._send_bytes(b"not found", status=404)
            return
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        try:
            text = body.decode("utf-8")
        except UnicodeDecodeError:
            self._send_bytes(b'{"ok":false,"error":"utf8"}', "application/json", 400)
            return
        with LOCK:
            MARKS.parent.mkdir(parents=True, exist_ok=True)
            if MARKS.is_file():
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                shutil.copy2(MARKS, MARKS.with_name(f"{MARKS.stem}.{stamp}{MARKS.suffix}"))
            MARKS.write_text(text, encoding="utf-8", newline="\n")
        rows = sum(1 for ln in text.splitlines() if ln.strip() and not ln.startswith("#")) - 1
        out = {"ok": True, "path": str(MARKS), "rows": max(rows, 0),
               "saved": datetime.now().isoformat(timespec="seconds")}
        self._send_bytes(json.dumps(out).encode(), "application/json")


def main() -> int:
    global ROOT, MARKS
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True, help="folder holding viewer.html + the 360p mp4s")
    ap.add_argument("--marks", required=True, help="CSV the pipeline reads (written by /save)")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    ROOT = Path(args.dir).expanduser().resolve()
    MARKS = Path(args.marks).expanduser().resolve()
    if not (ROOT / "viewer.html").is_file():
        print(f"WARNING: {ROOT/'viewer.html'} not found")
    print(f"serving   {ROOT}")
    print(f"marks     {MARKS}")
    print(f"open      http://localhost:{args.port}/viewer.html")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
