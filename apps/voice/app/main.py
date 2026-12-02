"""Bigspy AI Voice Studio – desktop entry point (pywebview window + Python API)."""
import os
from pathlib import Path


def _model_cached() -> bool:
    home = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface")
    hub = Path(os.environ.get("HF_HUB_CACHE") or home / "hub")
    return all((hub / d / "snapshots").exists() for d in (
        "models--pnnbao-ump--VieNeu-TTS-v3-Turbo", "models--OpenMOSS-Team--MOSS-Audio-Tokenizer-Nano-ONNX"))


# Model already downloaded → don't touch the network on start (fast, works offline).
# Must be decided before huggingface_hub is imported anywhere.
if "HF_HUB_OFFLINE" not in os.environ and _model_cached():
    os.environ["HF_HUB_OFFLINE"] = "1"
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
import traceback  # noqa: E402

import webview  # noqa: E402

from . import fileserver, importer, updater, winutil  # noqa: E402
from .engine import Engine, split_blocks  # noqa: E402
from .paths import data_dir, resource_dir  # noqa: E402
from .version import APP_NAME, GITHUB_REPO, __version__  # noqa: E402

WINDOW_TITLE = f"{APP_NAME}"


def _ok(**kw):
    return {"ok": True, **kw}


def _err(e):
    traceback.print_exc()
    return {"ok": False, "error": str(e)}


def safe(fn):
    def wrap(*a, **kw):
        try:
            return fn(*a, **kw)
        except Exception as e:
            return _err(e)

    wrap.__name__ = fn.__name__
    return wrap


def _log_path():
    return Path(os.path.abspath(os.path.dirname(os.sys.argv[0]))) / "logs" / "app.log"


class Api:
    def __init__(self):
        self._window = None
        self._engine = Engine(emit=self._emit)

    def _emit(self, event, data):
        """Push an event to the UI (window.onEngineEvent)."""
        if not self._window:
            return
        if "file" in data and data["file"]:
            data = {**data, "url": fileserver.url_for(data["file"])}
        if event == "job" and data.get("result"):
            data["result"] = self._with_url(data["result"])
        payload = json.dumps({"event": event, "data": data}, ensure_ascii=False)
        try:
            self._window.evaluate_js(f"window.onEngineEvent && window.onEngineEvent({payload})")
        except Exception:
            pass

    @staticmethod
    def _with_url(res):
        return {**res, "url": fileserver.url_for(res["file"])}

    # --- app ---
    @safe
    def app_info(self):
        return _ok(name=APP_NAME, version=__version__, repo=GITHUB_REPO, data_dir=str(data_dir()),
                   log=str(_log_path()), settings=self._engine.get_settings(), stats=self._engine.stats(),
                   offline=os.environ.get("HF_HUB_OFFLINE") == "1")

    @safe
    def warmup(self):
        threading.Thread(target=self._warm, daemon=True).start()
        return _ok()

    def _warm(self):
        try:
            self._engine.prune_cache()
        except Exception:
            pass
        try:
            self._engine.ensure_loaded()
        except Exception:
            pass

    @safe
    def model_status(self):
        return _ok(status=self._engine.status, error=self._engine.error)

    @safe
    def save_settings(self, patch):
        return _ok(settings=self._engine.save_settings(patch))

    @safe
    def open_url(self, url):
        if not str(url).startswith("https://"):
            raise ValueError("Liên kết không hợp lệ")
        os.startfile(url) if hasattr(os, "startfile") else webview.windows[0].load_url(url)
        return _ok()

    @safe
    def open_path(self, which):
        p = {"data": data_dir(), "outputs": data_dir() / "outputs", "logs": _log_path().parent}[which]
        p.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["explorer", str(p)])
        return _ok()

    @safe
    def cache_info(self):
        return _ok(**self._engine.cache_info())

    @safe
    def clear_cache(self):
        return _ok(**self._engine.prune_cache(everything=True))

    # --- draft ---
    @safe
    def load_draft(self):
        return _ok(draft=self._engine.load_draft())

    @safe
    def save_draft(self, draft):
        return _ok(saved=self._engine.save_draft(draft))

    # --- voices ---
    @safe
    def list_voices(self):
        return _ok(voices=self._engine.voices())

    @safe
    def preview_voice(self, voice):
        p = self._engine.preview(voice)
        return _ok(url=fileserver.url_for(p))

    @safe
    def pick_file(self, kind="audio"):
        en = self._engine.get_settings().get("lang") == "en"
        everything = "All files (*.*)" if en else "Tất cả (*.*)"
        types = {
            "audio": ("Audio (*.wav;*.mp3;*.flac;*.m4a;*.ogg)" if en else "Âm thanh (*.wav;*.mp3;*.flac;*.m4a;*.ogg)", everything),
            "text": ("Text (*.txt;*.docx;*.srt)" if en else "Văn bản (*.txt;*.docx;*.srt)", everything),
            "image": ("Images (*.png;*.jpg;*.jpeg;*.webp)" if en else "Ảnh (*.png;*.jpg;*.jpeg;*.webp)", everything),
        }[kind]
        res = self._window.create_file_dialog(webview.OPEN_DIALOG, file_types=types)
        return _ok(path=res[0] if res else None)

    @safe
    def file_url(self, path):
        """Temporary copy of an arbitrary local file so the UI can play it (e.g. a clone sample)."""
        tmp = data_dir() / "cache" / ("sample" + os.path.splitext(path)[1].lower())
        shutil.copyfile(path, tmp)
        return _ok(url=fileserver.url_for(tmp))

    @safe
    def save_upload(self, name, b64):
        """A file dropped onto the window (read in the browser) → temp file we can use."""
        import base64

        ext = os.path.splitext(name)[1].lower()
        if ext not in (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".txt", ".docx", ".srt", ".png", ".jpg", ".jpeg", ".webp"):
            raise ValueError("Định dạng file không hỗ trợ")
        dst = data_dir() / "cache" / f"upload{ext}"
        dst.write_bytes(base64.b64decode(b64.split(",", 1)[-1]))
        return _ok(path=str(dst))

    @safe
    def add_voice(self, name, path, denoise=True):
        self._engine.add_cloned_voice(name, path, bool(denoise))
        return _ok(voices=self._engine.voices())

    @safe
    def remove_voice(self, name):
        self._engine.remove_cloned_voice(name)
        return _ok(voices=self._engine.voices())

    @safe
    def set_voice_image(self, name, path):
        """Custom picture for a cloned voice (stored next to its sample)."""
        ext = os.path.splitext(path)[1].lower() or ".png"
        dst = data_dir() / "voices" / f"avatar_{self._engine._key(name)}{ext}"
        for old in (data_dir() / "voices").glob(f"avatar_{self._engine._key(name)}.*"):
            old.unlink(missing_ok=True)
        shutil.copyfile(path, dst)
        s = self._engine.get_settings()
        imgs = s.get("voice_images", {})
        imgs[name] = dst.name
        self._engine.save_settings({"voice_images": imgs})
        return _ok(url=fileserver.url_for(dst))

    @safe
    def voice_images(self):
        s = self._engine.get_settings()
        out = {}
        for name, fname in (s.get("voice_images") or {}).items():
            p = data_dir() / "voices" / fname
            if p.exists():
                out[name] = fileserver.url_for(p)
        return _ok(images=out)

    # --- text ---
    @safe
    def import_text(self, path=None):
        if not path:
            path = self.pick_file("text").get("path")
            if not path:
                return _ok(blocks=None)
        return _ok(blocks=split_blocks(importer.read_text(path)), name=os.path.basename(path))

    @safe
    def split_text(self, text):
        return _ok(blocks=split_blocks(text))

    # --- generation ---
    @safe
    def generate(self, blocks, settings, only=None, force=None):
        return _ok(job=self._engine.start_job(blocks, settings, only, force))

    @safe
    def cancel(self, job_id):
        return _ok(cancelled=self._engine.cancel_job(job_id))

    @safe
    def block_status(self, blocks, settings):
        items = self._engine.block_status(blocks, settings)
        for it in items:
            it["url"] = fileserver.url_for(it["file"]) if it["file"] else None
        return _ok(items=items)

    @safe
    def takes(self, block, settings):
        items = self._engine.takes(block, settings)
        return _ok(items=[{**t, "url": fileserver.url_for(t["file"])} for t in items])

    @safe
    def use_take(self, block, settings, file):
        items = self._engine.use_take(block, settings, file)
        return _ok(items=[{**t, "url": fileserver.url_for(t["file"])} for t in items])

    @safe
    def render(self, blocks, settings, record=True):
        """Re-apply speed/pitch/volume/format to already generated blocks (no model call)."""
        return _ok(result=self._with_url(self._engine.render(blocks, settings, record=bool(record))))

    # --- files / history ---
    @safe
    def history(self):
        items = [{**h, "url": fileserver.url_for(h["file"])} for h in self._engine.history()]
        return _ok(items=items, stats=self._engine.stats())

    @safe
    def delete_history(self, file=None):
        self._engine.delete_history(file)
        return self.history()

    @safe
    def save_as(self, path, suggested=None):
        s = self._engine.get_settings()
        start = s.get("last_save_dir") or ""
        name = suggested or os.path.basename(path)
        res = self._window.create_file_dialog(webview.SAVE_DIALOG, directory=start, save_filename=name)
        if not res:
            return _ok(saved=None)
        dst = res if isinstance(res, str) else res[0]
        if not os.path.splitext(dst)[1]:
            dst += os.path.splitext(path)[1]
        shutil.copyfile(path, dst)
        self._engine.save_settings({"last_save_dir": os.path.dirname(dst)})
        return _ok(saved=dst)

    @safe
    def reveal(self, path=None):
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.Popen(["explorer", str(data_dir() / "outputs")])
        return _ok()

    # --- updates ---
    @safe
    def check_update(self):
        return _ok(**updater.check())

    @safe
    def install_update(self, url, sums_url=None, name=None):
        def progress(p):
            self._emit("update", {"progress": round(p, 3)})

        updater.download_and_install(url, progress, sums_url, name)
        return _ok()


def main():
    winutil.set_app_id()
    if not winutil.single_instance(WINDOW_TITLE):
        return
    fileserver.start()
    api = Api()
    win = api._engine.get_settings().get("window") or {}
    x, y = win.get("x"), win.get("y")
    if x is not None and y is not None:
        # The title bar (a point near the top-left corner) must be on a connected monitor, else centre.
        if not winutil.point_on_screen(int(x) + 60, int(y) + 15):
            x = y = None
    index = resource_dir() / "ui" / "index.html"
    icon = resource_dir() / "assets" / "icon.ico"
    window = webview.create_window(
        WINDOW_TITLE, str(index), js_api=api,
        width=int(win.get("w", 1320)), height=int(win.get("h", 840)),
        x=x, y=y, min_size=(980, 640), background_color="#0b0d14",
        maximized=bool(win.get("max")),
    )
    api._window = window
    state = {"max": bool(win.get("max"))}

    def on_shown():
        winutil.style_window(WINDOW_TITLE, str(icon) if icon.exists() else None)

    def on_closing():
        if api._engine.busy():
            en = api._engine.get_settings().get("lang") == "en"
            ok = window.create_confirmation_dialog(
                "Bigspy AI Voice Studio",
                "Audio is still being generated. Close anyway? Finished paragraphs are kept." if en else
                "Đang tạo giọng nói. Vẫn đóng ứng dụng? Các đoạn đã tạo xong vẫn được giữ lại.")
            if not ok:
                return False
        try:
            geo = {"max": state["max"]}
            if not state["max"]:
                geo.update(w=window.width, h=window.height, x=window.x, y=window.y)
            else:
                geo.update({k: win[k] for k in ("w", "h", "x", "y") if k in win})
            api._engine.save_settings({"window": geo})
        except Exception:
            pass

    window.events.shown += on_shown
    window.events.closing += on_closing
    window.events.maximized += lambda *a: state.update(max=True)
    window.events.restored += lambda *a: state.update(max=False)
    webview.start(debug=bool(os.environ.get("BIGSPY_DEBUG")), private_mode=False)


if __name__ == "__main__":
    main()
