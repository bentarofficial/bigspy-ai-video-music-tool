"""VieNeu-TTS wrapper: voices, cloned-voice library, block-based generation jobs.

Every call into the model goes through ``self._infer_lock`` (one model, one queue).
Blocks are cached by (text, voice, expressiveness): unchanged blocks are never regenerated.
"""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import audio
from .paths import data_dir

PREVIEW_TEXT = "Xin chào, mình là giọng đọc của Bigspy AI Voice Studio. Rất vui được đồng hành cùng bạn."
DEFAULT_SETTINGS = {
    "speed": 1.0,
    "pitch": 0,
    "volume": 1.0,
    "temperature": 0.8,
    "silence": 0.15,
    "format": "mp3",
    "normalize": True,
}


def parse_label(label: str, vid: str):
    """'⭐ Trúc Ly — Nữ · Bắc · Phong cách tự nhiên' -> structured voice card data."""
    featured = label.startswith("⭐")
    rest = label.lstrip("⭐ ").strip()
    name, _, meta = rest.partition("—")
    tags = [t.strip() for t in meta.split("·") if t.strip()]
    gender = tags[0] if tags and tags[0] in ("Nam", "Nữ") else ""
    rest_tags = tags[1:] if gender else tags
    region = next((t for t in rest_tags if t in ("Bắc", "Trung", "Nam")), "")
    style = next((re.sub(r"^(Phong cách|Giọng đọc)\s*", "", t).strip() for t in tags
                  if t.startswith(("Phong cách", "Giọng đọc"))), "")
    return {
        "id": vid,
        "name": name.strip() or vid,
        "gender": gender,
        "region": region,
        "style": style,
        "featured": featured,
        "label": label,
        "kind": "preset",
    }


def split_blocks(text: str, max_len=600):
    """Split pasted text into editor blocks: by blank/new lines, long paragraphs by sentence."""
    blocks = []
    for para in re.split(r"\n\s*\n|\n", text or ""):
        para = para.strip()
        if not para:
            continue
        if len(para) <= max_len:
            blocks.append(para)
            continue
        cur = ""
        for sent in re.split(r"(?<=[.!?…])\s+", para):
            if cur and len(cur) + len(sent) + 1 > max_len:
                blocks.append(cur)
                cur = sent
            else:
                cur = f"{cur} {sent}".strip()
        if cur:
            blocks.append(cur)
    return blocks


class Job:
    def __init__(self, blocks, settings):
        self.id = uuid.uuid4().hex[:12]
        self.blocks = blocks
        self.settings = settings
        self.cancel = False
        self.state = "queued"  # queued | running | done | cancelled | error
        self.done = 0
        self.error = ""
        self.result = None


def engine_tag() -> str:
    """Identifies the SDK + model build, so cached audio is never reused across engine upgrades."""
    try:
        from importlib.metadata import version

        ver = version("vieneu")
    except Exception:
        ver = "?"
    snap = ""
    try:
        home = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface")
        hub = Path(os.environ.get("HF_HUB_CACHE") or home / "hub")
        ref = hub / "models--pnnbao-ump--VieNeu-TTS-v3-Turbo" / "refs" / "main"
        snap = ref.read_text(encoding="utf-8").strip()[:12]
    except Exception:
        pass
    try:
        import perth  # noqa: F401  (watermarked and unmarked audio must not share a cache entry)

        wm = "wm" if getattr(perth, "PerthImplicitWatermarker", None) else "nowm"
    except Exception:
        wm = "nowm"
    return f"{ver}:{snap}:{wm}"


class Engine:
    MAX_HISTORY = 300

    def __init__(self, emit=None):
        self._tts = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self.emit = emit or (lambda event, data: None)
        self.status = "idle"  # idle | loading | ready | error
        self.error = ""
        self.root = data_dir()
        for sub in ("cache", "previews", "renders", "takes"):
            (self.root / sub).mkdir(exist_ok=True)
        self.library_file = self.root / "voices.json"
        self.history_file = self.root / "history.json"
        self.settings_file = self.root / "settings.json"
        self.jobs = {}
        self._io_lock = threading.RLock()  # read-modify-write of settings/history/voices from several threads
        self.tag = engine_tag()
        for p in (self.root / "cache").glob("*.tmp.wav"):  # left over when the app was closed mid-block
            p.unlink(missing_ok=True)

    # ---------- model ----------
    def ensure_loaded(self):
        with self._load_lock:
            if self._tts is not None:
                return self._tts
            self.status = "loading"
            self.emit("model", {"status": "loading"})
            try:
                from vieneu import Vieneu  # heavy import, do lazily

                try:
                    tts = Vieneu()
                except Exception:
                    # Started offline (model looked cached) but something is missing: go online once.
                    if os.environ.get("HF_HUB_OFFLINE") != "1":
                        raise
                    os.environ["HF_HUB_OFFLINE"] = "0"
                    try:
                        import huggingface_hub.constants as hc

                        hc.HF_HUB_OFFLINE = False
                    except Exception:
                        pass
                    self.emit("model", {"status": "loading", "note": "download"})
                    tts = Vieneu()
                for v in self._read_json(self.library_file, []):
                    ref = self.root / "voices" / v["file"]
                    if ref.exists():
                        try:
                            tts.add_voice(v["name"], str(ref), denoise=bool(v.get("denoise", True)))
                        except Exception:
                            pass
                self._tts = tts
                self.status = "ready"
                self.emit("model", {"status": "ready"})
            except Exception as e:
                self.status = "error"
                self.error = str(e)
                self.emit("model", {"status": "error", "error": str(e)})
                raise
            return self._tts

    def _infer(self, text, voice, temperature=0.8, silence=0.15):
        tts = self.ensure_loaded()
        with self._infer_lock:
            return tts, tts.infer(
                text, voice=voice, temperature=float(temperature), silence_p=float(silence), show_progress=False
            )

    # ---------- settings / favourites ----------
    def get_settings(self):
        s = dict(DEFAULT_SETTINGS)
        s.update(self._read_json(self.settings_file, {}))
        s.setdefault("favorites", [])
        return s

    def save_settings(self, patch: dict):
        with self._io_lock:
            s = self.get_settings()
            s.update(patch or {})
            self._write_json(self.settings_file, s)
            return s

    # ---------- voices ----------
    def voices(self):
        tts = self.ensure_loaded()
        presets = [parse_label(label, vid) for label, vid in tts.list_preset_voices()]
        cloned = [
            {"id": v["name"], "name": v["name"], "gender": "", "region": "", "style": "Giọng của tôi",
             "featured": False, "label": v["name"], "kind": "cloned", "created": v.get("created")}
            for v in self.cloned_voices()
        ]
        return cloned + presets

    def cloned_voices(self):
        return self._read_json(self.library_file, [])

    def add_cloned_voice(self, name: str, src_path: str, denoise: bool = True):
        name = (name or "").strip()
        if not name:
            raise ValueError("Tên giọng không được để trống")
        if any(v["name"] == name for v in self.cloned_voices()):
            raise ValueError("Đã có giọng trùng tên")
        tts = self.ensure_loaded()
        ext = Path(src_path).suffix.lower() or ".wav"
        fname = f"{uuid.uuid4().hex}{ext}"
        dst = self.root / "voices" / fname
        shutil.copyfile(src_path, dst)
        with self._infer_lock:
            tts.add_voice(name, str(dst), denoise=bool(denoise))
        with self._io_lock:
            lib = self.cloned_voices()
            # Remember the flag: on the next start the voice must be enrolled exactly the same way.
            lib.append({"name": name, "file": fname, "created": int(time.time()), "denoise": bool(denoise)})
            self._write_json(self.library_file, lib)
        return lib

    def remove_cloned_voice(self, name: str):
        with self._io_lock:
            return self._remove_cloned_voice(name)

    def _remove_cloned_voice(self, name: str):
        keep = []
        for v in self.cloned_voices():
            if v["name"] == name:
                (self.root / "voices" / v["file"]).unlink(missing_ok=True)
                for p in (self.root / "previews").glob(f"{self._key(name)}*"):
                    p.unlink(missing_ok=True)
                for p in (self.root / "voices").glob(f"avatar_{self._key(name)}.*"):
                    p.unlink(missing_ok=True)
                if self._tts is not None:
                    try:
                        self._tts.remove_voice(name)
                    except Exception:
                        pass
            else:
                keep.append(v)
        self._write_json(self.library_file, keep)
        s = self.get_settings()
        patch = {}
        for k in ("voice_images", "avatar_seed"):
            d = dict(s.get(k) or {})
            if d.pop(name, None) is not None:
                patch[k] = d
        if s.get("favorites") and name in s["favorites"]:
            patch["favorites"] = [f for f in s["favorites"] if f != name]
        if patch:
            self.save_settings(patch)
        return keep

    def preview(self, voice: str) -> Path:
        """Short sample of a voice, generated once and cached."""
        out = self.root / "previews" / f"{self._key(voice)}.wav"
        if not out.exists():
            tts, wav = self._infer(PREVIEW_TEXT, voice)
            tts.save(wav, str(out))
        return out

    # ---------- block generation ----------
    @staticmethod
    def _key(*parts):
        return hashlib.sha1("|".join(map(str, parts)).encode("utf-8")).hexdigest()[:20]

    def block_path(self, text, voice, temperature, silence):
        return self.root / "cache" / f"{self._key(text.strip(), voice, round(float(temperature), 2), round(float(silence), 2), self.tag)}.wav"

    # ---------- takes (keep earlier versions of a block so the user can pick the best) ----------
    MAX_TAKES = 3

    def _stash_take(self, current: Path):
        """Move the current audio of a block aside as an older take (keep the newest MAX_TAKES)."""
        if not current.exists():
            return
        dst = self.root / "takes" / f"{current.stem}_{int(time.time() * 1000)}.wav"
        current.replace(dst)
        old = sorted((self.root / "takes").glob(f"{current.stem}_*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in old[self.MAX_TAKES:]:
            p.unlink(missing_ok=True)

    def takes(self, block, settings):
        s = {**self.get_settings(), **(settings or {})}
        cur = self.block_path(block["text"], block["voice"], s["temperature"], s["silence"])
        old = sorted((self.root / "takes").glob(f"{cur.stem}_*.wav"), key=lambda p: p.stat().st_mtime)
        items = [{"file": str(p), "current": False} for p in old]
        if cur.exists():
            items.append({"file": str(cur), "current": True})
        return items

    def use_take(self, block, settings, file):
        """Swap an older take in as the block's current audio (the current one becomes a take)."""
        s = {**self.get_settings(), **(settings or {})}
        cur = self.block_path(block["text"], block["voice"], s["temperature"], s["silence"])
        src = Path(file).resolve()
        if src.parent != (self.root / "takes").resolve() or not src.name.startswith(cur.stem + "_"):
            raise ValueError("Bản đọc không hợp lệ")
        tmp = cur.with_suffix(".swap.wav")
        src.replace(tmp)
        if cur.exists():
            cur.replace(src)  # old current keeps the chosen take's slot
        tmp.replace(cur)
        return self.takes(block, settings)

    # ---------- storage housekeeping ----------
    def cache_info(self):
        total, files = 0, 0
        for sub in ("cache", "previews", "renders", "takes"):
            for p in (self.root / sub).glob("*"):
                if p.is_file():
                    total += p.stat().st_size
                    files += 1
        return {"bytes": total, "files": files}

    def prune_cache(self, max_bytes=2 * 1024**3, max_age_days=30, everything=False):
        """Delete old cached audio: everything, or files older than max_age_days, then oldest-first above max_bytes."""
        files = [p for sub in ("cache", "takes", "renders", "previews") for p in (self.root / sub).glob("*") if p.is_file()]
        now = time.time()
        keep = []
        for p in files:
            if everything or now - p.stat().st_mtime > max_age_days * 86400:
                p.unlink(missing_ok=True)
            else:
                keep.append(p)
        keep.sort(key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in keep)
        while keep and total > max_bytes:
            p = keep.pop(0)
            total -= p.stat().st_size
            p.unlink(missing_ok=True)
        return self.cache_info()

    # ---------- draft (current project) ----------
    def load_draft(self):
        return self._read_json(self.root / "draft.json", None)

    def save_draft(self, draft):
        self._write_json(self.root / "draft.json", draft)
        return True

    def block_status(self, blocks, settings):
        """Which blocks already have cached audio (so the UI can show ✓ without regenerating)."""
        s = {**self.get_settings(), **(settings or {})}
        res = []
        for b in blocks:
            p = self.block_path(b["text"], b["voice"], s["temperature"], s["silence"])
            res.append({"id": b["id"], "ready": p.exists(), "file": str(p) if p.exists() else None})
        return res

    def start_job(self, blocks, settings, only=None, force=None):
        """Generate blocks. ``only``: ids to generate (others are used only if cached).
        ``force``: ids whose cached audio is discarded first ("try another take")."""
        blocks = [b for b in blocks if (b.get("text") or "").strip()]
        if not blocks:
            raise ValueError("Chưa có văn bản để đọc")
        if any(not b.get("voice") for b in blocks):
            raise ValueError("Hãy chọn giọng đọc")
        for j in self.jobs.values():
            if j.state in ("queued", "running"):
                j.cancel = True
        job = Job(blocks, {**self.get_settings(), **(settings or {})})
        job.only = set(only) if only else None
        if force:
            s = job.settings
            for b in blocks:
                if b["id"] in force:
                    self._stash_take(self.block_path(b["text"], b["voice"], s["temperature"], s["silence"]))
        self.jobs = {k: j for k, j in self.jobs.items() if j.state in ("queued", "running")}
        self.jobs[job.id] = job
        threading.Thread(target=self._run_job, args=(job,), daemon=True).start()
        return job.id

    def busy(self) -> bool:
        return any(j.state in ("queued", "running") for j in self.jobs.values())

    def cancel_job(self, job_id):
        j = self.jobs.get(job_id)
        if j:
            j.cancel = True
        return True

    def _run_job(self, job: Job):
        s = job.settings
        job.state = "running"
        total = len(job.blocks)
        self.emit("job", {"job": job.id, "state": "running", "done": 0, "total": total})
        try:
            parts = []
            for i, b in enumerate(job.blocks):
                if job.cancel:
                    job.state = "cancelled"
                    self.emit("job", {"job": job.id, "state": "cancelled", "done": i, "total": total})
                    return
                p = self.block_path(b["text"], b["voice"], s["temperature"], s["silence"])
                cached = p.exists()
                if not cached and job.only is not None and b["id"] not in job.only:
                    job.done = i + 1
                    continue
                if not cached:
                    self.emit("block", {"job": job.id, "id": b["id"], "state": "working"})
                    t0 = time.time()
                    tts, wav = self._infer(b["text"], b["voice"], s["temperature"], s["silence"])
                    tmp = p.with_suffix(".tmp.wav")
                    tts.save(wav, str(tmp))
                    tmp.replace(p)
                    secs = round(time.time() - t0, 1)
                else:
                    secs = 0
                parts.append(p)
                job.done = i + 1
                try:
                    dur = round(audio.duration(p), 2)
                except Exception:
                    dur = 0
                self.emit("block", {"job": job.id, "id": b["id"], "state": "done", "file": str(p),
                                    "cached": cached, "seconds": secs, "dur": dur})
                self.emit("job", {"job": job.id, "state": "running", "done": i + 1, "total": total})
            if len(parts) == len(job.blocks):
                job.result = self.render(job.blocks, s, record=job.only is None)
            job.state = "done"
            self.emit("job", {"job": job.id, "state": "done", "done": total, "total": total, "result": job.result})
        except Exception as e:
            job.state = "error"
            job.error = str(e)
            self.emit("job", {"job": job.id, "state": "error", "error": str(e)})

    def render(self, blocks, settings, record=False):
        """Join cached blocks and apply speed/pitch/volume/format. No model calls."""
        s = {**self.get_settings(), **(settings or {})}
        blocks = [b for b in blocks if (b.get("text") or "").strip()]
        parts = []
        for b in blocks:
            p = self.block_path(b["text"], b["voice"], s["temperature"], s["silence"])
            if not p.exists():
                raise ValueError("Còn đoạn chưa được tạo giọng")
            parts.append(p)
        rid = self._key(*(str(p) for p in parts), *(p.stat().st_mtime_ns for p in parts),
                        s["speed"], s["pitch"], s["volume"], s["format"], s["normalize"])
        if record:  # same content and settings already in History: reuse that file, no new entry
            for h in self._read_json(self.history_file, []):
                if h.get("rid") == rid and Path(h["file"]).exists() and Path(h["file"]).with_suffix(".srt").exists():
                    return {"file": h["file"], "srt": str(Path(h["file"]).with_suffix(".srt")),
                            "duration": h.get("duration") or 0}
        joined = self.root / "renders" / f"{rid}_raw.wav"
        spans = audio.join(parts, joined, gap_s=max(0.25, float(s["silence"]) * 3))
        fmt = "mp3" if s["format"] == "mp3" else "wav"
        first = re.sub(r"[^\w]+", "_", blocks[0]["text"][:30], flags=re.UNICODE).strip("_") or "audio"
        if record:
            stem = f"{time.strftime('%Y%m%d_%H%M%S')}_{first}"
            out = self.root / "outputs" / f"{stem}.{fmt}"
            n = 2
            while out.exists():  # two exports within the same second must not share a file
                out = self.root / "outputs" / f"{stem}_{n}.{fmt}"
                n += 1
        else:  # live preview after a settings change: overwrite one scratch file
            out = self.root / "renders" / f"preview.{fmt}"
        audio.process(joined, out, s["speed"], s["pitch"], s["volume"], fmt, bool(s["normalize"]))
        srt_text = audio.srt(spans, [b["text"] for b in blocks], float(s["speed"]))
        out.with_suffix(".srt").write_text(srt_text, encoding="utf-8")
        joined.unlink(missing_ok=True)
        try:
            dur = audio.duration(out)
        except Exception:
            dur = spans[-1][1] / float(s["speed"])
        result = {"file": str(out), "srt": str(out.with_suffix(".srt")), "duration": round(dur, 2)}
        if record:
            voices = sorted({b["voice"] for b in blocks})
            with self._io_lock:
                hist = self._read_json(self.history_file, [])
                hist.insert(0, {
                "rid": rid,
                "file": str(out),
                "text": " ".join(b["text"] for b in blocks)[:300],
                "voice": ", ".join(voices),
                "created": int(time.time()),
                "duration": result["duration"],
                "blocks": blocks,
                "settings": {k: s[k] for k in DEFAULT_SETTINGS},
                })
                for old in hist[self.MAX_HISTORY:]:  # entries that fall off the list: delete their files too
                    Path(old["file"]).unlink(missing_ok=True)
                    Path(old["file"]).with_suffix(".srt").unlink(missing_ok=True)
                self._write_json(self.history_file, hist[:self.MAX_HISTORY])
        return result

    # ---------- history ----------
    def history(self):
        return [h for h in self._read_json(self.history_file, []) if Path(h["file"]).exists()]

    def delete_history(self, file=None):
        with self._io_lock:
            return self._delete_history(file)

    def _delete_history(self, file=None):
        hist = self._read_json(self.history_file, [])
        keep = []
        for h in hist:
            if file is None or h["file"] == file:
                Path(h["file"]).unlink(missing_ok=True)
                Path(h["file"]).with_suffix(".srt").unlink(missing_ok=True)
            else:
                keep.append(h)
        self._write_json(self.history_file, keep)
        return self.history()

    def stats(self):
        hist = self._read_json(self.history_file, [])
        changed = False
        for h in hist:  # files from v0.1.0 have no duration: measure once and remember
            if not h.get("duration") and Path(h["file"]).exists():
                try:
                    h["duration"] = round(audio.duration(h["file"]), 2)
                    changed = True
                except Exception:
                    pass
        if changed:
            with self._io_lock:
                cur = {h["file"]: h for h in self._read_json(self.history_file, [])}
                for h in hist:
                    if h.get("duration") and h["file"] in cur:
                        cur[h["file"]]["duration"] = h["duration"]
                self._write_json(self.history_file, list(cur.values()))
        secs = sum(float(h.get("duration") or 0) for h in hist)
        chars = sum(sum(len(b["text"]) for b in h.get("blocks", [])) or len(h.get("text", "")) for h in hist)
        return {"minutes": round(secs / 60, 1), "chars": chars, "count": len(hist)}

    # ---------- helpers ----------
    @staticmethod
    def _read_json(path: Path, default):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    @staticmethod
    def _write_json(path: Path, data):
        tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
