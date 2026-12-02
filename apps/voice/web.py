"""Bigspy AI Voice Studio chạy như một tab trong trình duyệt (thay cho cửa sổ pywebview).

UI gọi window.pywebview.api.<tên>(...) -> shim chuyển thành POST /voice/api/<tên>;
sự kiện engine (window.onEngineEvent) được đẩy về qua long-poll GET /voice/events.
Hộp thoại mở/lưu file dùng tkinter ngay trên máy (server chạy local).
"""
import json
import os
import queue
import sys
import threading
import types

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

# Không cần pywebview khi chạy trong trình duyệt: tạo module giả chỉ với các hằng số main.py dùng.
try:
    import webview  # noqa: F401
except ImportError:
    _wv = types.ModuleType("webview")
    _wv.OPEN_DIALOG, _wv.FOLDER_DIALOG, _wv.SAVE_DIALOG = 10, 20, 30
    _wv.windows = []
    sys.modules["webview"] = _wv

# main.py tự bật HF_HUB_OFFLINE khi đã có model; trong app gộp, các tab khác vẫn cần tải model -> trả lại.
_hf_offline = os.environ.get("HF_HUB_OFFLINE")
from .app import fileserver  # noqa: E402
from .app import main as vmain  # noqa: E402

if _hf_offline is None:
    os.environ.pop("HF_HUB_OFFLINE", None)
from .app.paths import resource_dir  # noqa: E402

UI = resource_dir() / "ui"
_events: "queue.Queue[str]" = queue.Queue()
_dlg_lock = threading.Lock()


def _parse_types(file_types):
    out = []
    for t in file_types or ():
        label, _, pat = t.partition("(")
        out.append((label.strip(), pat.rstrip(")").replace(";", " ")))
    return out or [("*", "*.*")]


class _BrowserWindow:
    """Đứng thay cửa sổ pywebview: gom sự kiện cho long-poll, mở hộp thoại bằng tkinter."""

    def evaluate_js(self, js):
        _events.put(js)

    def create_file_dialog(self, kind, directory="", save_filename="", file_types=(), **_):
        import tkinter as tk
        from tkinter import filedialog

        with _dlg_lock:
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            try:
                if kind == vmain.webview.SAVE_DIALOG:
                    p = filedialog.asksaveasfilename(parent=root, initialdir=directory or None,
                                                     initialfile=save_filename)
                    return p or None
                p = filedialog.askopenfilename(parent=root, filetypes=_parse_types(file_types))
                return [p] if p else None
            finally:
                root.destroy()


class _WebApi(vmain.Api):
    def check_update(self):
        # Cập nhật đi theo bản Bigspy AI Video Music Tool, không tự cập nhật riêng tab này.
        return vmain._ok(available=False)


_api = None
_api_lock = threading.Lock()


def api():
    global _api
    with _api_lock:
        if _api is None:
            fileserver.start()
            _api = _WebApi()
            _api._window = _BrowserWindow()
    return _api


SHIM = """<script>
window.pywebview = { api: new Proxy({}, { get: (_, name) => async (...args) => {
  const r = await fetch('api/' + name, { method: 'POST', body: JSON.stringify(args) }); return r.json(); } }) };
(async function pump(){ for(;;){ try { const r = await fetch('events'); const list = await r.json();
  for (const js of list) { try { (0, eval)(js); } catch(e) { console.error(e); } } } catch(e) { await new Promise(r=>setTimeout(r,1000)); } } })();
window.addEventListener('load', () => window.dispatchEvent(new Event('pywebviewready')));
</script>"""

app = FastAPI(title="Bigspy AI Voice Studio")


@app.get("/", include_in_schema=False)
def index():
    html = (UI / "index.html").read_text(encoding="utf-8")
    html = html.replace('<script src="icons.js">', SHIM + '<script src="icons.js">', 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/events", include_in_schema=False)
def events():
    out = []
    try:
        out.append(_events.get(timeout=20))
        while True:
            out.append(_events.get_nowait())
    except queue.Empty:
        pass
    return JSONResponse(out)


@app.post("/api/{name}", include_in_schema=False)
async def call(name: str, request: Request):
    fn = getattr(api(), name, None)
    if name.startswith("_") or not callable(fn):
        return JSONResponse({"ok": False, "error": "no such api"}, 404)
    args = json.loads((await request.body()) or b"[]")
    from starlette.concurrency import run_in_threadpool
    return JSONResponse(await run_in_threadpool(fn, *args))


app.mount("/", StaticFiles(directory=UI), name="voice-ui")
