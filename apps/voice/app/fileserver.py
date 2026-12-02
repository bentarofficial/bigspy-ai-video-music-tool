"""Tiny localhost file server for audio in the user's data folder (supports Range for seeking).

Only files inside data_dir() are served, and only on 127.0.0.1 with a random token.
"""
import mimetypes
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .paths import data_dir

TOKEN = secrets.token_urlsafe(16)
ROOT = data_dir().resolve()
_server = None


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path != "/f" or q.get("t", [""])[0] != TOKEN:
            return self.send_error(403)
        try:
            p = (ROOT / q.get("p", [""])[0]).resolve()
            p.relative_to(ROOT)
        except Exception:
            return self.send_error(403)
        if not p.is_file():
            return self.send_error(404)
        size = p.stat().st_size
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a) if a else max(0, size - int(b))
            end = int(b) if a and b else size - 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (ConnectionResetError, BrokenPipeError):
                    break
                left -= len(chunk)


def start():
    global _server
    if _server is None:
        _server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=_server.serve_forever, daemon=True).start()
    return _server.server_address[1]


def url_for(path) -> str:
    """URL for a file in data_dir() (cache-busted by mtime)."""
    p = Path(path).resolve()
    rel = p.relative_to(ROOT).as_posix()
    v = p.stat().st_mtime_ns if p.exists() else 0  # ns: preview files are rewritten several times a second
    return f"http://127.0.0.1:{start()}/f?t={TOKEN}&p={quote(rel)}&v={v}"
