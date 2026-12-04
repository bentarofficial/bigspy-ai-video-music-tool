"""Web server localhost: tải nhạc lên, theo dõi tiến trình, chỉnh phụ đề/tiêu đề, render lại."""
import asyncio
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from make_video import slugify  # noqa: E402
from musicvideo.config import CACHE_DIR, CLIPS_DIR, EXPORTS_DIR, OUTPUT_DIR, PUBLIC_DIR, REMOTION_DIR, SIZES, UPLOADS_DIR, load_env  # noqa: E402

UPLOADS = UPLOADS_DIR
LOGOS = ROOT / "logos"  # thư viện logo kênh, giữ qua các lần mở app / cập nhật
LOGO_EXT = {".png", ".webp", ".jpg", ".jpeg", ".svg"}
ENV_FILE = ROOT / ".env"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # không bật cửa sổ console trên Windows

from server.karaoke import router as karaoke_router  # noqa: E402

app = FastAPI(title="Bigspy AI Studio")
app.include_router(karaoke_router)

# Starlette lưu file multipart lớn xuống thư mục tạm trước khi gọi endpoint.
# Dùng cùng ổ với dữ liệu để tránh lỗi mơ hồ khi ổ C (TEMP mặc định) đầy.
TEMP_DIR = CACHE_DIR / "tmp"
TEMP_DIR.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(TEMP_DIR)
os.environ["TMP"] = os.environ["TEMP"] = str(TEMP_DIR)


def _disk_full(exc: OSError) -> None:
    if exc.errno == 28:
        raise HTTPException(507, "Ổ lưu dữ liệu đã đầy. Hãy giải phóng dung lượng hoặc đặt AI_MUSIC_VIDEO_DATA_DIR trong file .env sang ổ còn trống.") from exc
    raise exc


@app.on_event("startup")
def _cleanup_update_leftovers():
    from server import updater
    updater.cleanup_old()
    # bản đóng gói / hồ sơ Chrome Remotion bỏ lại sau các lần render lỗi hoặc bị dừng (có thể tới hàng chục GB)
    from musicvideo import render_tmp
    render_tmp.clean_leftovers(TEMP_DIR, older_than=0)
    # app con (Reup Douyin) được mount nên sự kiện startup của nó không chạy -> nạp giọng đọc ở đây
    import threading as _th
    from apps.reup.backend import voices as _rv
    _th.Thread(target=_rv.load, daemon=True).start()
    _queue_boot()

STATIC = Path(__file__).parent / "static"
PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=PUBLIC_DIR), name="media")
app.mount("/editor-assets", StaticFiles(directory=STATIC / "editor"), name="editor-assets")
procs: dict[str, subprocess.Popen] = {}
import threading
from server import proctree


# ---------- tiện ích ----------
def job_dir(job_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]+", job_id):
        raise HTTPException(400, "job id không hợp lệ")
    d = OUTPUT_DIR / job_id
    if not d.exists():
        raise HTTPException(404, "không có job")
    return d


def read_meta(d: Path) -> dict:
    f = d / "job.json"
    return json.loads(f.read_text(encoding="utf-8-sig")) if f.exists() else {}


def write_meta(d: Path, meta: dict) -> None:
    (d / "job.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def status_of(job_id: str, d: Path) -> str:
    p = procs.get(job_id)
    if p and p.poll() is None:
        return "running"
    meta = read_meta(d)
    if meta.get("status") == "queued":
        return "queued" if queue_pos(job_id) else "stopped"
    if meta.get("status") == "running":
        # p is None: server đã khởi động lại giữa chừng -> tiến trình cũ không còn
        meta["status"] = "stopped" if p is None else ("done" if p.returncode == 0 else "error")
        if meta.pop("exporting", None) and meta["status"] == "stopped":
            meta["status"] = "done"  # xuất video bị ngắt giữa chừng: dự án vẫn còn nguyên
        write_meta(d, meta)
    return meta.get("status", "unknown")


def _start(job_id: str, d: Path, args: list[str]) -> None:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    log = open(d / "log.txt", "a", encoding="utf-8")
    log.write(f"\n===== {time.strftime('%H:%M:%S')} =====\n")
    log.flush()
    procs[job_id] = subprocess.Popen(
        [sys.executable, str(ROOT / "make_video.py"), *args],
        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=env, creationflags=NO_WINDOW,
    )
    gen_ids.add(job_id)
    meta = read_meta(d)
    meta["status"] = "running"
    meta.pop("queued", None)
    write_meta(d, meta)


# ---------- hàng chờ: mỗi lúc chỉ tạo 1 dự án; xuất video được ưu tiên (tạm dừng dự án đang tạo) ----------
QUEUE_FILE = OUTPUT_DIR / "queue.json"
gen_ids: set[str] = set()      # job đang chạy make_video (không phải xuất video)
paused: set[str] = set()       # job đang tạo bị tạm dừng để ưu tiên xuất video
_qlock = threading.RLock()


def _queue_read() -> list[dict]:
    try:
        q = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
        return [x for x in q if isinstance(x, dict) and x.get("id")]
    except (OSError, ValueError):
        return []


def _queue_write(q: list[dict]) -> None:
    QUEUE_FILE.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")


def queue_pos(job_id: str) -> int:
    return next((i + 1 for i, x in enumerate(_queue_read()) if x["id"] == job_id), 0)


def _queue_remove(job_id: str) -> bool:
    with _qlock:
        q = _queue_read()
        n = [x for x in q if x["id"] != job_id]
        if len(n) != len(q):
            _queue_write(n)
        return len(n) != len(q)


def _alive(job_id: str) -> bool:
    p = procs.get(job_id)
    return bool(p and p.poll() is None)


def _gen_running() -> bool:
    return any(_alive(j) for j in gen_ids)


def _export_running() -> bool:
    return any(_alive(j) for j in procs if j not in gen_ids)


def spawn(job_id: str, d: Path, args: list[str]) -> None:
    """Chạy make_video ngay nếu không có dự án nào đang tạo, ngược lại xếp vào hàng chờ."""
    with _qlock:
        if not _gen_running() and not _queue_read():
            _start(job_id, d, args)
            return
        q = [x for x in _queue_read() if x["id"] != job_id] + [{"id": job_id, "args": args}]
        _queue_write(q)
        meta = read_meta(d)
        meta.update(status="queued")
        write_meta(d, meta)
        with open(d / "log.txt", "a", encoding="utf-8") as log:
            log.write(f"\n⏳ Đang chờ (thứ {len(q)}) – sẽ tự chạy khi dự án trước xong.\n")


def _queue_tick() -> None:
    with _qlock:
        for j in list(gen_ids):
            if not _alive(j):
                gen_ids.discard(j)
                paused.discard(j)
        exporting = _export_running()
        for j in list(gen_ids):
            if exporting and j not in paused:
                proctree.suspend(procs[j].pid)
                paused.add(j)
                with open(OUTPUT_DIR / j / "log.txt", "a", encoding="utf-8") as log:
                    log.write("\n⏸ Tạm dừng – đang ưu tiên xuất video.\n")
            elif not exporting and j in paused:
                proctree.resume(procs[j].pid)
                paused.discard(j)
                with open(OUTPUT_DIR / j / "log.txt", "a", encoding="utf-8") as log:
                    log.write("\n▶ Xuất video xong, chạy tiếp.\n")
        if _gen_running() or exporting:
            return
        q = _queue_read()
        while q:
            x = q.pop(0)
            d = OUTPUT_DIR / x["id"]
            if d.exists() and read_meta(d).get("status") == "queued":
                _queue_write(q)
                _start(x["id"], d, x.get("args") or [])
                return
        _queue_write(q)


def _queue_loop() -> None:
    while True:
        try:
            _queue_tick()
        except Exception as e:
            print(f"  (hàng chờ lỗi: {e})")
        time.sleep(2)


def _queue_boot() -> None:
    """Mở lại app: dự án đang tạo dở hoặc đang chờ được xếp lại hàng chờ và tự chạy tiếp."""
    q = _queue_read()
    ids = {x["id"] for x in q}
    front = []
    for d in OUTPUT_DIR.iterdir() if OUTPUT_DIR.exists() else []:
        if not (d / "job.json").exists() or d.name in ids:
            continue
        meta = read_meta(d)
        if meta.get("status") == "running" and not meta.get("exporting") and meta.get("args"):
            args = [a for a in meta["args"] if a != "--render"]
            if args and Path(args[0]).exists():
                meta["status"] = "queued"
                write_meta(d, meta)
                front.append({"id": d.name, "args": args})
                with open(d / "log.txt", "a", encoding="utf-8") as log:
                    log.write("\n▶ Mở lại app – chạy tiếp từ bước đang dở…\n")
    q = [x for x in front + q if (OUTPUT_DIR / x["id"]).exists()]
    _queue_write(q)
    threading.Thread(target=_queue_loop, daemon=True).start()


# ---------- trang & cài đặt ----------
@app.get("/favicon.png")
@app.get("/favicon.ico")
def favicon():
    return FileResponse(STATIC / "favicon.png", media_type="image/png")


@app.get("/", response_class=HTMLResponse)
def home():
    """Tab chính Bigspy AI Studio: tổng quan dự án gần đây của mọi công cụ."""
    html = (Path(__file__).parent / "static" / "home.html").read_text(encoding="utf-8")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/music", response_class=HTMLResponse)
def index():
    html = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


# ---------- lựa chọn đã lưu trên form Tạo video (giữ qua mọi lần tắt/mở app) ----------
PREFS = ROOT / "prefs.json"


@app.get("/api/prefs")
def get_prefs():
    try:
        return json.loads(PREFS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@app.post("/api/prefs")
def set_prefs(body: dict):
    clean = {str(k)[:40]: v for k, v in body.items() if isinstance(v, (str, bool, int, float))}
    clean = {k: (v[:200] if isinstance(v, str) else v) for k, v in list(clean.items())[:60]}
    PREFS.write_text(json.dumps(clean, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True}


# ---------- lựa chọn hộp thoại Xuất video + mẫu xuất riêng của người dùng ----------
EXPORT_PREFS = ROOT / "export_prefs.json"
_XKEYS = {"height": int, "quality": str, "fps": int, "format": str, "speed": str, "abr": int}


def _xopts(o) -> dict:
    out = {}
    for k, t in _XKEYS.items():
        try:
            if isinstance(o, dict) and o.get(k) is not None:
                out[k] = t(o[k]) if t is int else str(o[k])[:20]
        except (TypeError, ValueError):
            pass
    return out


@app.get("/api/export-prefs")
def get_export_prefs():
    try:
        d = json.loads(EXPORT_PREFS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"last": d.get("last") or {}, "presets": d.get("presets") or []}


@app.post("/api/export-prefs")
def set_export_prefs(body: dict):
    d = get_export_prefs()
    if "last" in body:
        d["last"] = _xopts(body["last"])
    if isinstance(body.get("presets"), list):
        d["presets"] = [{"name": str(p.get("name", ""))[:40].strip(), **_xopts(p)}
                        for p in body["presets"][:30] if isinstance(p, dict) and str(p.get("name", "")).strip()]
    EXPORT_PREFS.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/update")
def update_check():
    from server import updater
    return updater.check()


@app.post("/api/update")
def update_apply():
    from server import updater
    if any(p.poll() is None for p in procs.values()):
        raise HTTPException(409, "Đang có video chạy — đợi xong hoặc dừng rồi hãy cập nhật.")
    try:
        return updater.apply()
    except Exception as e:
        raise HTTPException(500, f"Cập nhật lỗi: {e}")


@app.get("/api/settings")
def get_settings():
    load_env()
    mask = lambda v: (v[:4] + "…" + v[-4:]) if v and len(v) > 10 else ("đã đặt" if v else "")
    return {"PIXABAY_API_KEY": mask(os.environ.get("PIXABAY_API_KEY", "")),
            "claudeCli": bool(shutil.which("claude")),
            "claudeEnabled": os.environ.get("CLAUDE_DISABLED", "") != "1",
            "codexCli": bool(shutil.which("codex")),
            "codexEnabled": os.environ.get("CODEX_DISABLED", "") != "1",
            "codexModels": _codex_models()}


def _codex_hint(desc: str) -> str:
    """Hậu tố dễ hiểu như model Claude: (nhanh) / (cân bằng) / (mạnh nhất) — đoán từ mô tả tiếng Anh của Codex."""
    d = desc.lower()
    for keys, hint in ((("most capable", "frontier", "smartest", "strongest", "flagship", "hardest"), "mạnh nhất"),
                       (("balanced", "everyday", "general"), "cân bằng"),
                       (("fast", "affordable", "mini", "simple", "easier", "light"), "nhanh"),
                       (("reason", "deep", "complex"), "hiểu sâu")):
        if any(k in d for k in keys):
            return f" ({hint}{', đời cũ' if 'legacy' in d else ''})"
    return " (đời cũ)" if "legacy" in d else ""


def _codex_models() -> list[dict]:
    """Model Codex mà gói ChatGPT đang đăng nhập được dùng (đọc cache của Codex CLI)."""
    try:
        data = json.loads((Path.home() / ".codex" / "models_cache.json").read_text(encoding="utf-8"))
        return [{"slug": m["slug"], "name": (m.get("display_name") or m["slug"]) + _codex_hint(m.get("description", ""))}
                for m in data.get("models", []) if m.get("visibility", "list") == "list" and m.get("slug")]
    except Exception:
        return []


def _set_env(key: str, val: str | None) -> None:
    """Ghi (hoặc xoá khi val=None) một dòng trong .env và trong os.environ."""
    lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines() if ENV_FILE.exists() else []
    lines = [l for l in lines if not l.startswith(key + "=")]
    if val is None:
        os.environ.pop(key, None)
    else:
        lines.append(f"{key}={val}")
        os.environ[key] = val
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


@app.post("/api/settings")
def save_settings(PIXABAY_API_KEY: str = Form("")):
    if PIXABAY_API_KEY.strip():
        _set_env("PIXABAY_API_KEY", PIXABAY_API_KEY.strip())
    return get_settings()


@app.post("/api/settings/{service}/{action}")
def toggle_service(service: str, action: str):
    if action not in {"connect", "disconnect"}:
        raise HTTPException(400, "action không hợp lệ")
    if service == "pixabay":
        if action == "connect":
            raise HTTPException(400, "Dán key Pixabay rồi bấm Kết nối")
        _set_env("PIXABAY_API_KEY", None)
    elif service == "claude":
        _set_env("CLAUDE_DISABLED", None if action == "connect" else "1")
    elif service == "codex":
        _set_env("CODEX_DISABLED", None if action == "connect" else "1")
    else:
        raise HTTPException(404, "Dịch vụ không tồn tại")
    return get_settings()


# ---------- thư viện logo ----------
def _logo_path(name: str) -> Path:
    f = LOGOS / Path(name).name
    if f.suffix.lower() not in LOGO_EXT or not f.is_file():
        raise HTTPException(404, "Không có logo này")
    return f


@app.get("/api/logos")
def list_logos():
    if not LOGOS.exists():
        return []
    fs = sorted((f for f in LOGOS.iterdir() if f.suffix.lower() in LOGO_EXT), key=lambda f: f.stat().st_mtime, reverse=True)
    return [{"name": f.name, "url": f"/api/logos/{f.name}?v={int(f.stat().st_mtime)}"} for f in fs]


@app.get("/api/logos/{name}")
def get_logo(name: str):
    return FileResponse(_logo_path(name))


@app.post("/api/logos")
async def add_logo(file: UploadFile = File(...)):
    name = file.filename or "logo.png"
    try:
        name = name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    ext = Path(name).suffix.lower()
    if ext not in LOGO_EXT:
        raise HTTPException(400, "logo chỉ nhận png, webp, jpg, svg (nên dùng PNG nền trong suốt)")
    data = await file.read()
    if len(data) > 5_000_000:
        raise HTTPException(400, "logo tối đa 5 MB")
    LOGOS.mkdir(exist_ok=True)
    stem = slugify(Path(name).stem)[:40] or "logo"
    f = LOGOS / f"{stem}{ext}"
    i = 2
    while f.exists() and f.read_bytes() != data:  # trùng tên khác nội dung -> đánh số
        f = LOGOS / f"{stem}-{i}{ext}"
        i += 1
    f.write_bytes(data)
    return {"name": f.name}


@app.delete("/api/logos/{name}")
def delete_logo(name: str):
    _logo_path(name).unlink()
    return {"ok": True}


# ---------- cắt nhạc: tải riêng đoạn đã chọn, giữ nguyên định dạng và chất lượng gốc ----------
@app.post("/api/cut-audio")
async def cut_audio(audio: UploadFile = File(...), start: float = Form(0.0), end: float = Form(0.0)):
    from starlette.background import BackgroundTask
    from musicvideo.audio import FFMPEG

    name = audio.filename or "audio.wav"
    try:
        name = name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    ext = Path(name).suffix.lower() or ".wav"
    tmp = Path(tempfile.mkdtemp(prefix="cut-"))
    src, dst = tmp / f"src{ext}", tmp / f"out{ext}"
    src.write_bytes(await audio.read())
    cmd = [FFMPEG, "-y", "-loglevel", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src)]
    if end > start:
        cmd += ["-t", f"{end - start:.3f}"]
    # -c copy: không mã hoá lại -> WAV ra WAV, MP3 ra MP3, chất lượng y hệt file gốc
    cmd += ["-map", "0:a", "-map_metadata", "0", "-c", "copy", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode or not dst.exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise HTTPException(500, "không cắt được nhạc: " + (r.stderr or "")[-300:])

    def fmt(t: float) -> str:
        return f"{int(t // 60)}m{int(t % 60):02d}"

    label = f" ({fmt(start)}-{fmt(end)})" if end > start else ""
    return FileResponse(dst, filename=f"{Path(name).stem}{label}{ext}",
                        background=BackgroundTask(shutil.rmtree, tmp, ignore_errors=True))


# ---------- bản nghe thử nhẹ cho sóng âm: bài dài (vd 2 tiếng) giải mã trong trình duyệt bị hết RAM ----------
@app.post("/api/preview-audio")
async def preview_audio(audio: UploadFile = File(...), rate: int = Form(8000)):
    from starlette.background import BackgroundTask
    from musicvideo.audio import FFMPEG

    rate = max(3000, min(48000, rate))
    tmp = Path(tempfile.mkdtemp(prefix="wave-"))
    src, dst = tmp / ("src" + (Path(audio.filename or "").suffix.lower() or ".bin")), tmp / "wave.wav"
    with open(src, "wb") as fh:
        shutil.copyfileobj(audio.file, fh, 1 << 20)
    r = await asyncio.to_thread(subprocess.run, [FFMPEG, "-y", "-loglevel", "error", "-i", str(src), "-vn",
                                "-ac", "1", "-ar", str(rate), "-c:a", "pcm_s16le", str(dst)],
                                capture_output=True, text=True)
    if r.returncode or not dst.exists():
        shutil.rmtree(tmp, ignore_errors=True)
        raise HTTPException(500, "không đọc được nhạc: " + (r.stderr or "")[-300:])
    return FileResponse(dst, media_type="audio/wav",
                        background=BackgroundTask(shutil.rmtree, tmp, ignore_errors=True))


# ---------- job ----------
@app.post("/api/jobs")
async def create_job(
    audio: UploadFile = File(...),
    title: str = Form(""), subtext: str = Form(""), lyrics: str = Form(""), out_name: str = Form(""),
    lang: str = Form(""), orientation: str = Form("portrait"), subtitle_mode: str = Form("karaoke"),
    title_animation: str = Form("zoom"), title_color: str = Form("#ffffff"), title_font: str = Form(""), subtext_font: str = Form(""), sub_font: str = Form(""),
    sub_color: str = Form("#ffffff"), sub_highlight: str = Form("#ffd23f"),
    sub_stroke: str = Form("#000000"), sub_stroke_width: float = Form(6), sub_size: float = Form(6.5),
    sub_position: str = Form("bottom"), layout: str = Form("classic"), title_pos: str = Form("center"), title_show: str = Form("intro"), title_size: str = Form("large"), sub_upper: str = Form("0"), sub_lookahead: int = Form(2),
    sub_in_dur: float = Form(0.3), sub_out_dur: float = Form(0.15),
    title_out: str = Form("fade"), sub_in: str = Form(""), sub_out: str = Form("fade"), theme: str = Form(""),
    whisper_model: str = Form("small"), no_lyrics: bool = Form(False),
    scene_length: float = Form(4.0),
    color_filter: str = Form("none"), filter_intensity: float = Form(1.0),
    claude_model: str = Form(""), claude_effort: str = Form(""), ai_model: str = Form(""),
    start: str = Form(""), end: str = Form(""),
    logo_name: str = Form(""), logo_position: str = Form("top-right"),
    logo_size: float = Form(14), logo_opacity: float = Form(0.9),
):
    if audio.filename:
        try:  # tên file UTF-8 đôi khi bị giải mã nhầm thành latin-1 ("Tá»«ng" -> "Từng")
            audio.filename = audio.filename.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    ext = Path(audio.filename or "song.mp3").suffix.lower()
    if ext not in {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}:
        raise HTTPException(400, "chỉ nhận mp3, wav, m4a, flac, ogg, aac")
    job_id = f"{slugify(title or Path(audio.filename or 'song').stem)[:40]}-{secrets.token_hex(2)}"
    d = OUTPUT_DIR / job_id
    src = UPLOADS / f"{job_id}{ext}"
    try:
        d.mkdir(parents=True, exist_ok=True)
        UPLOADS.mkdir(parents=True, exist_ok=True)
        if audio.size and shutil.disk_usage(UPLOADS).free < audio.size + (16 << 20):
            raise HTTPException(507, "Ổ lưu dữ liệu không đủ chỗ cho file nhạc. Hãy giải phóng dung lượng hoặc đặt AI_MUSIC_VIDEO_DATA_DIR trong file .env sang ổ còn trống.")
        with src.open("wb") as out:
            while chunk := await audio.read(1 << 20):
                out.write(chunk)
    except OSError as exc:
        src.unlink(missing_ok=True)
        _disk_full(exc)

    args = [str(src), "--job", job_id, "--orientation", orientation, "--subtitle-mode", subtitle_mode,
            "--title-animation", title_animation, "--title-color", title_color,
            "--whisper-model", whisper_model, "--scene-length", str(scene_length)]
    # Không render ngay: người dùng xem/sửa trong Studio rồi mới bấm "Xuất video" -> chỉ render 1 lần
    font_ok = lambda f: re.fullmatch(r"[A-Za-z0-9 ,\-]{1,80}", f)
    if font_ok(title_font): args += ["--title-font", title_font]
    if font_ok(subtext_font): args += ["--subtext-font", subtext_font]
    if font_ok(sub_font): args += ["--sub-font", sub_font]
    if re.fullmatch(r"#[0-9a-fA-F]{6}", sub_color): args += ["--sub-color", sub_color]
    if re.fullmatch(r"#[0-9a-fA-F]{6}", sub_highlight): args += ["--sub-highlight", sub_highlight]
    if re.fullmatch(r"#[0-9a-fA-F]{6}", sub_stroke): args += ["--sub-stroke", sub_stroke]
    args += ["--sub-stroke-width", str(max(0.0, min(16.0, sub_stroke_width))), "--sub-size", str(max(3.0, min(15.0, sub_size))),
             "--sub-lookahead", str(max(1, min(6, sub_lookahead))),
             "--sub-in-dur", str(max(0.1, min(2.0, sub_in_dur))), "--sub-out-dur", str(max(0.1, min(2.0, sub_out_dur)))]
    if sub_position in {"bottom", "center", "top"}: args += ["--sub-position", sub_position]
    if re.fullmatch(r"[a-z_]{1,20}", layout): args += ["--layout", layout]
    if title_pos in {"top", "center", "bottom", "hidden"}: args += ["--title-pos", title_pos]
    if title_show in {"intro", "always"}: args += ["--title-show", title_show]
    if title_size in {"small", "medium", "large"}: args += ["--title-size", title_size]
    if sub_upper == "1": args += ["--sub-upper"]
    for flag, v in (("--title-out", title_out), ("--sub-in", sub_in), ("--sub-out", sub_out)):
        if re.fullmatch(r"[a-z\-]{1,20}", v): args += [flag, v]
    if title: args += ["--title", title]
    if subtext: args += ["--subtitle-text", subtext]
    if lang: args += ["--lang", lang]
    if theme: args += ["--theme", theme]
    if re.fullmatch(r"[a-z0-9]{1,20}", color_filter) and color_filter != "none":
        args += ["--color-filter", color_filter, "--filter-intensity", f"{max(0.0, min(1.0, filter_intensity)):.2f}"]
    if re.fullmatch(r"[a-z0-9.\-]{1,60}", claude_model): args += ["--claude-model", claude_model]
    cli, _, m = ai_model.partition(":")  # "claude:claude-opus-5-5" | "codex:gpt-6-luna" | "codex:" (mặc định)
    if cli in {"claude", "codex"} and re.fullmatch(r"[a-z0-9.\-]{0,60}", m):
        args += ["--ai", cli]
        if m: args += [f"--{cli}-model", m]
    if claude_effort in {"low", "medium", "high", "xhigh", "max"}: args += ["--claude-effort", claude_effort]
    try:
        s, e = (float(start) if start else None), (float(end) if end else None)
    except ValueError:
        raise HTTPException(400, "thời điểm cắt không hợp lệ")
    if s is not None and s > 0: args += ["--start", f"{s:.3f}"]
    if e is not None and e > (s or 0): args += ["--end", f"{e:.3f}"]
    if no_lyrics: args.append("--no-lyrics")
    if logo_name:
        lf = _logo_path(logo_name)
        shutil.copyfile(lf, d / f"logo{lf.suffix.lower()}")
        args += ["--logo", str(d / f"logo{lf.suffix.lower()}"), "--logo-size", f"{max(3.0, min(50.0, logo_size)):.1f}",
                 "--logo-opacity", f"{max(0.0, min(1.0, logo_opacity)):.2f}"]
        if logo_position in {"top-right", "top-left", "bottom-right", "bottom-left"}:
            args += ["--logo-position", logo_position]
    if lyrics.strip():
        (d / "lyrics_input.txt").write_text(lyrics, encoding="utf-8")
        args += ["--lyrics", str(d / "lyrics_input.txt")]

    write_meta(d, {"id": job_id, "title": out_name.strip()[:120] or title or audio.filename, "songTitle": title, "created": time.time(), "status": "running",
                   "exportName": _safe_name(out_name or Path(audio.filename or job_id).stem), "args": args,
                   # nhớ file gốc + đoạn cắt: mất điện/lỗi vẫn chạy lại đúng file, đúng giây bắt đầu/kết thúc
                   "source": {"name": audio.filename or "", "size": src.stat().st_size, "copy": str(src),
                              "start": s if s and s > 0 else 0, "end": e if e is not None and e > (s or 0) else None}})
    spawn(job_id, d, args)
    return {"id": job_id}


@app.get("/api/jobs")
def list_jobs():
    out = []
    if OUTPUT_DIR.exists():
        for d in OUTPUT_DIR.iterdir():
            if (d / "job.json").exists():
                m = read_meta(d)
                m["status"] = status_of(d.name, d)
                m["hasVideo"] = (d / "video.mp4").exists()
                m["hasUnexportedEdits"] = _has_unexported_edits(d)
                m["queuePos"], m["paused"] = queue_pos(d.name), d.name in paused
                out.append(m)
    return sorted(out, key=lambda m: m.get("created", 0), reverse=True)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    d = job_dir(job_id)
    log = (d / "log.txt").read_text(encoding="utf-8", errors="replace") if (d / "log.txt").exists() else ""
    return {**read_meta(d), "status": status_of(job_id, d), "log": log[-6000:],
            "hasVideo": (d / "video.mp4").exists(), "hasProps": (d / "props.json").exists(),
            "hasUnexportedEdits": _has_unexported_edits(d), "hasTimeline": (d / "timeline.json").exists(),
            "aiUndo": (d / "timeline.ai-undo.json").exists(),
            "queuePos": queue_pos(job_id), "paused": job_id in paused}


def _has_unexported_edits(d: Path) -> bool:
    timeline, video = d / "timeline.json", d / "video.mp4"
    return timeline.is_file() and video.is_file() and timeline.stat().st_mtime_ns > video.stat().st_mtime_ns


@app.get("/api/jobs/{job_id}/video")
def get_video(job_id: str):
    f = job_dir(job_id) / "video.mp4"
    if not f.exists():
        raise HTTPException(404, "chưa có video")
    name = read_meta(job_dir(job_id)).get("exportName") or job_id
    return FileResponse(f, media_type="video/mp4", filename=f"{name}.mp4")


@app.get("/api/jobs/{job_id}/props")
def get_props(job_id: str):
    f = job_dir(job_id) / "props.json"
    if not f.exists():
        raise HTTPException(404, "chưa có props")
    return json.loads(f.read_text(encoding="utf-8"))


@app.put("/api/jobs/{job_id}/props")
def put_props(job_id: str, patch: dict):
    """Ghi đè các nhóm subtitle / title / lines / darken... rồi lưu lại."""
    f = job_dir(job_id) / "props.json"
    props = json.loads(f.read_text(encoding="utf-8"))
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(props.get(k), dict):
            props[k].update(v)
        else:
            props[k] = v
    f.write_text(json.dumps(props, ensure_ascii=False, indent=1), encoding="utf-8")
    return props


@app.post("/api/jobs/{job_id}/stop")
def stop_job(job_id: str):
    """Dừng job đang chạy cùng mọi tiến trình con (Whisper, tải clip, Remotion render)."""
    d = job_dir(job_id)
    if _queue_remove(job_id):
        meta = read_meta(d)
        meta["status"] = "stopped"
        write_meta(d, meta)
        with open(d / "log.txt", "a", encoding="utf-8") as log:
            log.write("\n■ Đã bỏ khỏi hàng chờ.\n")
    p = procs.get(job_id)
    if p and p.poll() is None:
        if job_id in paused:
            proctree.resume(p.pid)
            paused.discard(job_id)
        meta = read_meta(d)
        export = meta.pop("exporting", None)
        if export:  # huỷ xuất video: dự án trở về như trước khi bấm Xuất
            meta.update(status="done", exportCancelled=True, lastExport=export.get("prev"))
        else:
            meta["status"] = "stopped"
        write_meta(d, meta)
        subprocess.run(f"taskkill /PID {p.pid} /T /F", shell=True, capture_output=True)
        p.wait(timeout=10)
        if export:
            for f in d.glob("export.rendering.*"):
                f.unlink(missing_ok=True)
            shutil.rmtree(d / "render-public", ignore_errors=True)
        with open(d / "log.txt", "a", encoding="utf-8") as log:
            log.write("\n■ Đã huỷ xuất video.\n" if export else "\n■ Đã dừng theo yêu cầu.\n")
    return {"status": status_of(job_id, d)}


@app.patch("/api/jobs/{job_id}")
def rename_job(job_id: str, body: dict):
    """Đổi tên hiển thị của dự án (không đổi thư mục)."""
    d = job_dir(job_id)
    title = str(body.get("title", "")).strip()[:120]
    if not title:
        raise HTTPException(400, "Tên không được để trống")
    meta = read_meta(d)
    meta["title"] = title
    write_meta(d, meta)
    return meta


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    """Xoá dự án: dừng tiến trình (nếu có), xoá thư mục output và file nhạc đã tải lên."""
    d = job_dir(job_id)
    _queue_remove(job_id)
    p = procs.pop(job_id, None)
    if p and p.poll() is None:
        subprocess.run(f"taskkill /PID {p.pid} /T /F", shell=True, capture_output=True)
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
    for _ in range(5):  # Windows có thể giữ khoá file thêm chút sau khi kill
        try:
            shutil.rmtree(d)
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise HTTPException(500, "Không xoá được thư mục dự án (file đang bị khoá?)")
    for f in UPLOADS.glob(f"{job_id}.*"):
        f.unlink(missing_ok=True)
    shutil.rmtree(PUBLIC_DIR / "jobs" / job_id / "media", ignore_errors=True)  # media nhập trong Editor
    return {"ok": True}


@app.post("/api/jobs/{job_id}/render")
def rerender(job_id: str):
    d = job_dir(job_id)
    if status_of(job_id, d) in ("running", "queued"):
        raise HTTPException(409, "job đang chạy hoặc đang chờ")
    spawn(job_id, d, ["--render-only", str(d / "props.json")])
    return {"ok": True}


@app.post("/api/jobs/{job_id}/resume")
def resume_job(job_id: str):
    """Tiếp tục / chạy lại job đã dừng hoặc lỗi: bỏ qua các bước đã xong (audio, lời, từ khóa, clip đã tải)."""
    d = job_dir(job_id)
    if status_of(job_id, d) in ("running", "queued"):
        raise HTTPException(409, "job đang chạy hoặc đang chờ")
    args = read_meta(d).get("args")
    args = [a for a in (args or []) if a != "--render"]  # dự án cũ: không render tự động nữa
    if (d / "props.json").exists():  # đã chuẩn bị xong -> mở Studio xem rồi bấm Xuất video
        restore_clips(_props_srcs(d))
        meta = read_meta(d)
        meta["status"] = "done"
        write_meta(d, meta)
    elif args and Path(args[0]).exists():
        with open(d / "log.txt", "a", encoding="utf-8") as log:
            log.write("\n▶ Tiếp tục từ bước đang dở (bỏ qua các bước đã xong)…\n")
        spawn(job_id, d, args)
    elif args:  # bản sao file nhạc trong dự án bị mất -> nhờ người dùng chọn lại đúng file gốc
        src = read_meta(d).get("source") or {}
        raise HTTPException(409, {"needSource": True, "name": src.get("name") or Path(args[0]).name,
                                  "start": src.get("start"), "end": src.get("end")})
    else:
        raise HTTPException(400, "Dự án tạo từ bản cũ, không lưu đủ thông tin để tiếp tục. Hãy tạo lại.")
    return {"ok": True}


@app.post("/api/jobs/{job_id}/source")
async def replace_source(job_id: str, audio: UploadFile = File(...)):
    """Chọn lại file nhạc gốc cho dự án bị mất bản sao; giữ nguyên giây cắt đã lưu rồi chạy tiếp."""
    d = job_dir(job_id)
    if status_of(job_id, d) in ("running", "queued"):
        raise HTTPException(409, "job đang chạy hoặc đang chờ")
    meta = read_meta(d)
    args = meta.get("args")
    if not args:
        raise HTTPException(400, "Dự án không lưu đủ thông tin để chạy lại.")
    dst = Path(args[0])
    if Path(audio.filename or "").suffix.lower() != dst.suffix.lower():
        raise HTTPException(400, f"Cần đúng loại file {dst.suffix} như lúc tạo dự án")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("wb") as out:
            while chunk := await audio.read(1 << 20):
                out.write(chunk)
    except OSError as exc:
        dst.unlink(missing_ok=True)
        _disk_full(exc)
    size = (meta.get("source") or {}).get("size")
    if size and dst.stat().st_size != size:
        dst.unlink(missing_ok=True)
        raise HTTPException(400, "File khác với file lúc tạo dự án (khác dung lượng). Hãy chọn đúng file gốc.")
    return resume_job(job_id)


# ---------- Editor (timeline cắt ghép) ----------
MEDIA_EXT = {".mp4": "video", ".mov": "video", ".webm": "video", ".mkv": "video", ".m4v": "video",
             ".jpg": "image", ".jpeg": "image", ".png": "image", ".webp": "image", ".gif": "image",
             ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".aac": "audio", ".ogg": "audio", ".flac": "audio"}


@app.get("/editor", response_class=HTMLResponse)
def editor_page():
    html = (STATIC / "editor" / "editor.html").read_text(encoding="utf-8")
    # gắn ?v=<thời điểm sửa file> để trình duyệt luôn tải bản mới sau khi cập nhật
    for name in ("editor.css", "player.js", "editor.js"):
        v = int((STATIC / "editor" / name).stat().st_mtime)
        html = html.replace(f"/editor-assets/{name}\"", f"/editor-assets/{name}?v={v}\"")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


def _uid() -> str:
    return secrets.token_hex(4)


def blank_timeline(w: int, h: int) -> dict:
    return {"version": 1, "fps": 30, "width": w, "height": h, "background": "#000000",
            "tracks": [{"id": "t1", "kind": "mixed", "name": "Track 1"},
                       {"id": "v1", "kind": "main", "name": "Video chính"},
                       {"id": "a1", "kind": "mixed", "name": "Track 2"}],
            "clips": [], "media": []}


def _resolve_src(src: str) -> str:
    """Clip cũ có thể đã được chuẩn hoá thành *_n.mp4 sau khi job được tạo."""
    if not src or (PUBLIC_DIR / src).exists():
        return src
    alt = Path(src).with_name(Path(src).stem + "_n" + Path(src).suffix).as_posix()
    return alt if (PUBLIC_DIR / alt).exists() else src


def _logo_clip(lg: dict, w: int, h: int, dur: float) -> dict:
    """Logo ở góc -> clip ảnh "vừa khung" thu nhỏ, đặt đúng góc như bản render."""
    ar = 1.0
    try:
        from PIL import Image
        with Image.open(PUBLIC_DIR / lg["src"]) as im:
            ar = im.width / im.height
    except Exception:  # svg / ảnh lỗi -> coi như vuông
        pass
    base, m = min(w, h), min(w, h) * lg.get("margin", 4) / 100
    iw = base * lg.get("size", 14) / 100
    ih = iw / ar
    scale = iw / min(w, h * ar)  # ảnh "contain" trong khung full rồi scale
    v, hz = (lg.get("position") or "top-right").split("-")
    cx = m + iw / 2 if hz == "left" else w - m - iw / 2
    cy = m + ih / 2 if v == "top" else h - m - ih / 2
    return {"id": _uid(), "track": "t0", "type": "image", "src": lg["src"], "start": 0, "dur": dur, "name": "Logo", "isLogo": True,
            "fit": "contain", "x": round(cx / w * 100, 2), "y": round(cy / h * 100, 2), "scale": round(scale, 4),
            "opacity": lg.get("opacity", 1)}


def timeline_from_props(p: dict) -> dict:
    """Chuyển kết quả AI (props.json) thành timeline để chỉnh tiếp như trình dựng video."""
    tl = blank_timeline(p["width"], p["height"])
    tl["fps"] = p.get("fps", 30)
    tl["tracks"] = [{"id": "t1", "kind": "mixed", "name": "Tiêu đề"},
                    {"id": "t2", "kind": "mixed", "name": "Lời bài hát"},
                    {"id": "v1", "kind": "main", "name": "Video chính"},
                    {"id": "a1", "kind": "mixed", "name": "Nhạc"}]
    clips, media, seen = [], [], set()
    for s in p.get("scenes", []):
        dur = round(s["end"] - s["start"], 3)
        if dur <= 0:
            continue
        c = {"id": _uid(), "track": "v1", "type": "video", "start": s["start"], "dur": dur, "in": 0,
             "name": s.get("query") or Path(s["src"]).stem, "loop": True, "fit": "cover",
             "kenBurns": bool(p.get("kenBurns")), "dim": p.get("darken", 0), "volume": 0}
        t0 = s.get("transition", "none")
        tr = {"fade": "fade", "slide": "slide-left", "wipe": "wipe-left"}.get(t0) or             (t0 if t0 in {"dissolve-zoom", "blur-dissolve", "soft-push", "light-leak"} else None)
        if clips and tr and p.get("transitionSeconds"):
            c["transition"] = {"type": tr, "dur": p["transitionSeconds"]}
        if s.get("src"):
            s["src"] = _resolve_src(s["src"])
            c.update(src=s["src"], srcDur=s.get("clipDuration"))
            if s["src"] not in seen:
                seen.add(s["src"])
                media.append({"id": _uid(), "name": c["name"], "src": s["src"], "type": "video",
                              "duration": s.get("clipDuration")})
        else:
            c["type"] = "image"
        clips.append(c)
    dur = p.get("duration", 1)
    if p.get("audio"):
        clips.append({"id": _uid(), "track": "a1", "type": "audio", "src": p["audio"], "start": 0, "dur": dur,
                      "in": 0, "srcDur": dur, "name": "Bài hát", "volume": 1})
        media.append({"id": _uid(), "name": "Bài hát", "src": p["audio"], "type": "audio", "duration": dur})
    if p.get("lines"):
        for ln in p["lines"]:  # mỗi câu 1 clip riêng để sửa / kéo từng câu
            d = round(ln["end"] - ln["start"], 3)
            if d > 0 and ln.get("words"):
                clips.append({"id": _uid(), "track": "t2", "type": "lyrics", "start": ln["start"], "dur": d,
                              "in": ln["start"], "name": " ".join(w["text"] for w in ln["words"]),
                              "lines": [ln], "subtitle": p["subtitle"]})
    t = p.get("title") or {}
    if t.get("enabled") and t.get("text"):
        clips.append({"id": _uid(), "track": "t1", "type": "text", "start": t.get("start", 0),
                      "dur": t.get("duration", 3), "name": t["text"], "title": {**t, "start": 0}})
    lg = p.get("logo") or {}
    if lg.get("src") and (PUBLIC_DIR / lg["src"]).exists():
        tl["tracks"].insert(0, {"id": "t0", "kind": "mixed", "name": "Logo"})
        clips.append(_logo_clip(lg, p["width"], p["height"], dur))
        media.append({"id": _uid(), "name": "Logo", "src": lg["src"], "type": "image"})
    tl["clips"], tl["media"] = clips, media
    if p.get("colorFilter"):
        tl["filter"] = p["colorFilter"]
    return tl


@app.post("/api/projects")
def create_project(body: dict):
    """Dự án trống để tự cắt ghép."""
    title = str(body.get("title", "")).strip()[:120] or "Dự án mới"
    w, h = {**SIZES, "four5": (1080, 1350)}.get(body.get("orientation", "landscape"), SIZES["landscape"])
    job_id = f"{slugify(title)[:40]}-{secrets.token_hex(2)}"
    d = OUTPUT_DIR / job_id
    d.mkdir(parents=True, exist_ok=True)
    write_meta(d, {"id": job_id, "title": title, "created": time.time(), "status": "done", "kind": "edit"})
    (d / "timeline.json").write_text(json.dumps(blank_timeline(w, h), ensure_ascii=False), encoding="utf-8")
    return {"id": job_id}


# ---------- Clip Pixabay đã tải (dùng chung giữa các dự án) ----------
CLIP_RE = re.compile(r"^clips/pixabay_(\d+)_n\.mp4$")


def restore_clips(srcs) -> int:
    """Tải lại các clip Pixabay đã bị người dùng dọn mà dự án vẫn cần. Trả về số clip đã tải lại."""
    missing = sorted({int(m.group(1)) for s in srcs if isinstance(s, str) and (m := CLIP_RE.match(s))
                      and not (PUBLIC_DIR / s).is_file()})
    if not missing:
        return 0
    load_env()
    key = os.environ.get("PIXABAY_API_KEY", "")
    if not key:
        raise HTTPException(400, "Clip của dự án đã bị dọn, cần kết nối Pixabay (⚙ Cài đặt → Kho cảnh quay) để tải lại.")
    from musicvideo.pixabay import Pixabay
    px, n = Pixabay(key, CACHE_DIR, CLIPS_DIR), 0
    for vid in missing:
        try:
            hit = px.by_id(vid)
            if hit:
                px.download(hit)
                n += 1
        except Exception as e:  # noqa: BLE001 - thiếu 1 clip vẫn mở được dự án
            print(f"  ⚠ không tải lại được clip {vid}: {e}", flush=True)
    return n


def _tl_srcs(tl: dict) -> set:
    return {c.get("src") for c in tl.get("clips", [])} | {m.get("src") for m in tl.get("media", [])}


def _props_srcs(d: Path) -> set:
    f = d / "props.json"
    if not f.exists():
        return set()
    return set(re.findall(r'"(clips/pixabay_\d+_n\.mp4)"', f.read_text(encoding="utf-8")))


def _any_running() -> bool:
    return any(p.poll() is None for p in procs.values())


@app.get("/api/clips")
def clips_usage():
    files = [f for f in CLIPS_DIR.glob("*") if f.is_file()] if CLIPS_DIR.exists() else []
    return {"count": len(files), "bytes": sum(f.stat().st_size for f in files), "running": _any_running()}


@app.post("/api/clips/cleanup")
def clips_cleanup():
    if _any_running():
        raise HTTPException(409, "Đang có video được tạo — đợi xong rồi dọn.")
    freed = n = 0
    for f in (CLIPS_DIR.glob("*") if CLIPS_DIR.exists() else []):
        if f.is_file():
            try:
                size = f.stat().st_size
                f.unlink()
                freed += size
                n += 1
            except OSError:
                pass  # file đang bị khoá (Editor đang phát) -> bỏ qua
    return {"freed": freed, "count": n}


@app.get("/api/jobs/{job_id}/timeline")
def get_timeline(job_id: str):
    d = job_dir(job_id)
    f = d / "timeline.json"
    if f.exists():
        tl = json.loads(f.read_text(encoding="utf-8"))
    elif (d / "props.json").exists():
        tl = timeline_from_props(json.loads((d / "props.json").read_text(encoding="utf-8")))
    else:
        tl = None
    if tl is not None:
        if status_of(job_id, d) != "running":
            restore_clips(_tl_srcs(tl))
        return tl
    raise HTTPException(404, "Dự án chưa có dữ liệu để dựng (AI chưa chạy xong?)")


@app.put("/api/jobs/{job_id}/timeline")
def put_timeline(job_id: str, tl: dict):
    d = job_dir(job_id)
    if not isinstance(tl.get("clips"), list) or not isinstance(tl.get("tracks"), list):
        raise HTTPException(400, "timeline không hợp lệ")
    (d / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
    return {"ok": True}


AI_EDIT_PROMPT = """Bạn là trợ lý dựng video trong một trình biên tập timeline. Người dùng ra lệnh bằng lời,
bạn trả về các THAO TÁC để sửa timeline. Chỉ trả về đúng 1 khối JSON, không giải thích ngoài JSON:
{"reply": "<tóm tắt ngắn bằng tiếng Việt những gì đã làm>", "ops": [ ... ]}

Các thao tác được phép:
- {"op":"update","ids":["<clip id>",...],"set":{"<khoá>": <giá trị>, ...}}  // khoá có thể có dấu chấm, vd "subtitle.color", "transition.type"
- {"op":"delete","ids":["<clip id>",...]}
- {"op":"add","clip":{"track":"<track id>","type":"text","start":0,"dur":3,"name":"...","title":{"text":"...","fontSize":80,"color":"#ffffff"}}}
  // nếu cần track mới (vd chưa có track Tiêu đề) thì đặt "track":"new" và "trackName":"Tiêu đề"
- {"op":"pixabay","query":"English visual search terms","start":0,"dur":5,"track":"<track id>"}
  // thêm clip Pixabay khi người dùng yêu cầu cảnh quay mới; dùng từ khoá hình ảnh tiếng Anh, không tự bịa URL.
- {"op":"timeline","set":{"filter":{"preset":"warm","intensity":1,"brightness":0,"contrast":0,"saturation":0,"temperature":0,"tint":0,"vignette":0,"hue":0,"fade":0},"width":1080,"height":1920,"background":"#000000"}}
  // filter: intensity 0-1; brightness/contrast/saturation/temperature/tint -100..100; vignette/fade 0..100; hue -180..180.
  // Khi đổi filter, giữ nguyên các giá trị cũ không liên quan. "Tăng nhẹ" ~ 15-25.
  // preset: {presets}

CO KÉO / DỜI CLIP: dùng "update" với "start" (dời), "dur" (co/kéo dài), "in" (cắt bớt đầu nguồn, giây trong file gốc).
Với câu lời (lyrics) chỉ cần đổi start/dur/in, chữ karaoke tự co giãn theo khung. Tránh để clip cùng track chồng lên nhau.
Quy ước clip: start/dur tính bằng giây; video có volume (0-2), dim (0-1, làm tối), fit ("cover"/"contain"),
scale, x, y (% vị trí, 50 = giữa), kenBurns (bool), speed, fadeIn/fadeOut (giây),
transition {"type": "<một trong: {transitions}>", "dur": 0.5}. "Mờ chéo" = "fade".
Câu lời (type "lyrics") có subtitle {mode: karaoke|preview|full, fontFamily, fontSize, color, highlightColor,
strokeColor, strokeWidth, uppercase, position: bottom|center|top}. Chữ của mỗi câu nằm ở "name".
SỬA CHỮ PHỤ ĐỀ (lời):
- Người dùng nói phụ đề/lời sai, chưa khớp, cần tra lại lời bài hát -> {"op":"fix_lyrics","lyrics":""}
  (máy sẽ tự research lời chuẩn trên mạng rồi đối chiếu và sửa mọi câu, giữ thời gian karaoke).
  Nếu người dùng dán sẵn lời đúng trong yêu cầu, đưa toàn bộ lời đó vào "lyrics".
- Người dùng chỉ rõ một/vài câu cần đổi thành chữ gì -> {"op":"set_text","id":"<clip id>","text":"<chữ mới>"}
- Người dùng nói phụ đề lệch THỜI GIAN (chạy trước/chạy sau/chậm/nhanh hơn giọng hát, lệch câu, không khớp nhịp,
  "gen/render lại phụ đề") -> {"op":"resync_lyrics"} (máy nghe lại giọng hát, tạo lại toàn bộ thời gian phụ đề,
  giữ kiểu chữ). KHÔNG tự dời start/dur thủ công và KHÔNG dùng fix_lyrics cho lỗi thời gian.
ĐIỀU KHIỂN STUDIO (mọi nút/thao tác trong Studio đều gọi được; làm được nhiều bước trong một lệnh, theo đúng thứ tự):
- {"op":"track","id":"<track id>","set":{"hidden":true,"muted":true,"locked":false,"name":"..."}}  // ẩn/tắt tiếng/khoá/đổi tên track
- {"op":"replace_scene","ids":["<clip video id>",...],"query":"English visual search terms"}  // thay cảnh video bằng clip Pixabay mới;
  "ids":"all" = mọi cảnh Video chính (vd "đổi hết sang cảnh biển"). Mỗi lệnh tối đa 40 cảnh.
- {"op":"add_logo","name":"<tên file trong thư viện logo>","position":"top-right|top-left|bottom-right|bottom-left","size":14,"opacity":0.9}
  // thư viện logo: {logos}. Bỏ logo = delete clip có isLogo.
- {"op":"rename","title":"<tên dự án mới>"}
- {"op":"studio","cmd":"<lệnh>", ...}  với lệnh:
  "split" {"at":giây,"ids":[...] tuỳ chọn}   // tách clip tại thời điểm
  "duplicate" {"ids":[...]} | "delete" {"ids":[...],"ripple":true} (ripple = dồn clip phía sau lấp chỗ trống)
  "group" {"ids":[...]} | "ungroup" {"ids":[...]} | "detach_audio" {"ids":[clip video...]}
  "reorder" {"ids":[clip id theo THỨ TỰ MỚI]}   // sắp xếp lại các cảnh trên cùng track: xếp liền nhau theo thứ tự mới, giữ độ dài từng cảnh
  "align_scenes"   // dời điểm chuyển cảnh ra khoảng nghỉ giữa câu hát
  "add_lyric" {"at":giây,"text":"..."} | "add_cover" {"at":giây,"dur":3,"x":50,"y":85,"w":80,"h":14} (khung làm mờ che chữ/logo có sẵn)
  "add_text" {"at":giây,"text":"...","preset":"Tiêu đề|Chữ mờ dần|Gõ chữ|Nảy|Trượt lên|Neon|Hộp đen|Viền dày|Nhãn màu|Mờ ảo"}
  "add_track" | "seek" {"at":giây} | "play" | "pause" | "zoom_fit" | "undo" | "redo"
  "snap" {"on":bool} | "ripple" {"on":bool} | "safe_area" {"on":bool}
  "transitions" {"mode":"random|smooth|none"}   // đặt chuyển cảnh cho mọi chỗ nối
  "export" {"preset":"tiktok|youtube|reels|zalo","height":0|480|720|1080|1440|2160,"quality":"low|medium|high|best",
            "fps":0|24|25|30|50|60,"format":"mp4|hevc|webm|mp3","name":"tên file"}   // xuất video (luôn để CUỐI)
  "share"   // mở hộp đăng TikTok/mạng xã hội (người dùng tự bấm xác nhận đăng); để sau "export"
Khi đổi kiểu phụ đề, áp dụng cho MỌI clip lyrics. Chỉ dùng id có trong timeline. Không tự bịa file media mới.
Nếu yêu cầu không làm được, trả "ops": [] và giải thích trong "reply".

TIMELINE HIỆN TẠI (rút gọn):
{timeline}

ĐANG CHỌN: {selected}

YÊU CẦU: {request}
"""


def _compact_timeline(tl: dict) -> dict:
    clips = []
    for c in tl.get("clips", []):
        c = {k: v for k, v in c.items() if k not in ("lines", "words")}
        if c.get("type") == "lyrics":  # mọi câu dùng chung kiểu -> chỉ gửi kiểu ở câu đầu cho gọn
            if any(x.get("type") == "lyrics" for x in clips):
                c.pop("subtitle", None)
        clips.append(c)
    return {"width": tl.get("width"), "height": tl.get("height"), "fps": tl.get("fps"),
            "filter": tl.get("filter"), "tracks": tl.get("tracks"), "clips": clips,
            "media": [{"name": m.get("name"), "type": m.get("type")} for m in tl.get("media", [])]}


@app.post("/api/jobs/{job_id}/ai-cancel")
def ai_cancel(job_id: str):
    from musicvideo import llm
    return {"ok": llm.cancel(job_id)}


@app.post("/api/jobs/{job_id}/ai-edit")
def ai_edit(job_id: str, body: dict):
    from musicvideo import llm
    with llm.scope(job_id):
        return _ai_edit(job_id, body)


def _ai_edit(job_id: str, body: dict):
    from musicvideo import llm
    job_dir(job_id)
    req = (body.get("prompt") or "").strip()
    tl = body.get("timeline")
    images = [p for n in (body.get("images") or [])[:6] if (p := _ai_image_path(job_id, str(n))).exists()]
    if images and not req:
        req = "Xem ảnh đính kèm: tìm chỗ bị lỗi trên video và sửa lại cho đúng."
    if not req or not isinstance(tl, dict):
        raise HTTPException(400, "Thiếu câu lệnh hoặc timeline")
    if not llm.available():
        raise HTTPException(400, "Chưa kết nối Claude CLI hay Codex CLI (⚙ Cài đặt → Dịch vụ AI)")
    prompt = (AI_EDIT_PROMPT.replace("{timeline}", json.dumps(_compact_timeline(tl), ensure_ascii=False))
              .replace("{selected}", json.dumps(body.get("selected") or [], ensure_ascii=False))
              .replace("{presets}", ", ".join(body.get("presets") or []) or "warm, cool, cinematic, vintage, bw")
              .replace("{transitions}", ", ".join(body.get("transitions") or []) or "fade, slide-left, wipe-left")
              .replace("{logos}", ", ".join(x["name"] for x in list_logos()) or "(trống)")
              .replace("{request}", req))
    try:
        out = llm.ask(prompt, effort="low", timeout=300, images=[str(p) for p in images])
    except llm.Cancelled:
        raise HTTPException(499, "Đã huỷ lệnh AI")
    except Exception as e:
        raise HTTPException(500, f"AI lỗi: {e}")
    m = re.search(r"\{.*\}", out, re.S)
    try:
        res = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        res = None
    if not isinstance(res, dict) or not isinstance(res.get("ops"), list):
        raise HTTPException(500, "AI trả về không đúng định dạng: " + out.strip()[:200])
    reply, ops = str(res.get("reply") or ""), []
    pixabay_count = 0
    for o in res["ops"]:
        if not isinstance(o, dict):
            continue
        if o.get("op") == "fix_lyrics":
            r = fix_lyrics_ops(job_id, tl, str(o.get("lyrics") or ""))
            ops += r["ops"]
            reply = (reply + " " + r["reply"]).strip()
        elif o.get("op") == "resync_lyrics":
            r = resync_lyrics_ops(job_id, tl)
            ops += r["ops"]
            reply = (reply + " " + r["reply"]).strip()
        elif o.get("op") == "set_text":
            ops += set_text_ops(tl, str(o.get("id") or ""), str(o.get("text") or ""))
        elif o.get("op") == "pixabay":
            if pixabay_count >= 3:
                reply = (reply + " Mỗi lệnh chỉ thêm tối đa 3 clip Pixabay.").strip()
                continue
            pixabay_count += 1
            try:
                ops.append(pixabay_add_op(job_id, tl, o))
            except Exception as e:
                reply = (reply + f" Không thêm được clip Pixabay: {e}").strip()
        elif o.get("op") == "replace_scene":
            try:
                r = replace_scene_ops(job_id, tl, o)
                ops += r
                reply = (reply + f" Đã thay {len(r)} cảnh bằng clip Pixabay mới.").strip()
            except Exception as e:
                reply = (reply + f" Không thay được cảnh: {e}").strip()
        elif o.get("op") == "add_logo":
            try:
                ops.append(add_logo_op(job_id, tl, o))
            except Exception as e:
                reply = (reply + f" Không thêm được logo: {e}").strip()
        elif o.get("op") == "rename" and str(o.get("title") or "").strip():
            rename_job(job_id, {"title": o["title"]})
            ops.append({"op": "rename", "title": str(o["title"]).strip()[:120]})
        elif o.get("op") in {"update", "delete", "add", "timeline", "track", "studio"}:
            ops.append(o)
    return {"reply": reply, "ops": ops}


def replace_scene_ops(job_id: str, tl: dict, o: dict) -> list[dict]:
    """Thay nguồn các clip video (cảnh) bằng clip Pixabay mới theo từ khoá; giữ start/dur/hiệu ứng."""
    from musicvideo.pixabay import Pixabay
    load_env()
    key = os.environ.get("PIXABAY_API_KEY", "")
    if not key:
        raise ValueError("Chưa kết nối Pixabay (⚙ Cài đặt → Kho cảnh quay)")
    query = str(o.get("query") or "").strip()[:100]
    if not query:
        raise ValueError("Thiếu từ khoá")
    main = next((t["id"] for t in tl.get("tracks", []) if t.get("kind") == "main"), None)
    ids = o.get("ids")
    vids = [c for c in tl.get("clips", []) if c.get("type") in ("video", "image") and not c.get("isLogo")
            and ((ids == "all" and c.get("track") == main) or (isinstance(ids, list) and c.get("id") in ids))][:40]
    if not vids:
        raise ValueError("không có cảnh nào để thay")
    used = {int(m.group(1)) for c in tl.get("clips", []) if (m := re.search(r"pixabay_(\d+)", str(c.get("src") or "")))}
    px = Pixabay(key, CACHE_DIR, CLIPS_DIR, project_id=job_id)
    portrait = tl.get("height", 0) > tl.get("width", 0)
    out = []
    for c in vids:
        hit = px.find(query, float(c.get("dur") or 5) + 0.5, portrait, used)
        if not hit:
            break
        used.add(int(hit["id"]))
        src = px.download(hit).relative_to(PUBLIC_DIR).as_posix()
        sd = float(hit.get("duration") or c.get("dur") or 5)
        media = {"id": _uid(), "name": f"Pixabay: {query}", "src": src, "type": "video", "duration": sd}
        out.append({"op": "update", "ids": [c["id"]], "media": media,
                    "set": {"type": "video", "src": src, "srcDur": sd, "in": 0, "loop": True, "name": query, "volume": 0}})
    px.record_project(used)
    if not out:
        raise ValueError(f"không tìm thấy clip cho '{query}'")
    return out


def add_logo_op(job_id: str, tl: dict, o: dict) -> dict:
    f = _logo_path(str(o.get("name") or ""))
    if not f.is_file():
        raise ValueError("không có logo này trong thư viện")
    dst = PUBLIC_DIR / "jobs" / job_id / "media" / f"logo-{f.name}"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(f, dst)
    pos = o.get("position") if o.get("position") in {"top-right", "top-left", "bottom-right", "bottom-left"} else "top-right"
    end = max([c.get("start", 0) + c.get("dur", 0) for c in tl.get("clips", [])] or [10])
    lg = {"src": dst.relative_to(PUBLIC_DIR).as_posix(), "position": pos,
          "size": max(3.0, min(50.0, float(o.get("size") or 14))), "opacity": max(0.1, min(1.0, float(o.get("opacity") or 0.9)))}
    c = _logo_clip(lg, tl.get("width", 1080), tl.get("height", 1920), round(end, 3))
    c.pop("id", None)
    c["trackName"] = "Logo"
    return {"op": "add", "clip": c}


def pixabay_add_op(job_id: str, tl: dict, request: dict) -> dict:
    """Tìm, tải và chuẩn hoá một clip để Editor có thể thêm trực tiếp vào timeline."""
    from musicvideo.pixabay import Pixabay
    load_env()
    key = os.environ.get("PIXABAY_API_KEY", "")
    if not key:
        raise ValueError("Chưa kết nối Pixabay (⚙ Cài đặt → Kho cảnh quay)")
    query = str(request.get("query") or "").strip()[:100]
    if not query:
        raise ValueError("Thiếu từ khoá tìm kiếm")
    start = max(0.0, min(float(request.get("start") or 0), 24 * 3600))
    dur = max(1.0, min(float(request.get("dur") or 5), 60.0))
    used = {int(m.group(1)) for c in tl.get("clips", [])
            if (m := re.search(r"pixabay_(\d+)", str(c.get("src") or "")))}
    px = Pixabay(key, CACHE_DIR, CLIPS_DIR, project_id=job_id)
    hit = px.find(query, dur, tl.get("height", 0) > tl.get("width", 0), used)
    if not hit:
        raise ValueError(f"Không tìm thấy clip cho '{query}'")
    px.record_project(used | {int(hit["id"])})
    src = px.download(hit).relative_to(PUBLIC_DIR).as_posix()
    source_dur = float(hit.get("duration") or dur)
    media = {"id": _uid(), "name": f"Pixabay: {query}", "src": src, "type": "video", "duration": source_dur}
    track = str(request.get("track") or "new")
    clip = {"type": "video", "track": track, "trackName": "Video Pixabay", "src": src,
            "start": round(start, 3), "dur": round(min(dur, source_dur), 3), "srcDur": source_dur,
            "name": media["name"], "fit": "cover", "volume": 0}
    return {"op": "add_media", "media": media, "clip": clip}


def _lyric_clips(tl: dict) -> list[dict]:
    cs = [c for c in tl.get("clips", []) if c.get("type") == "lyrics" and c.get("lines")]
    return sorted(cs, key=lambda c: c.get("start", 0))


def _line_update(c: dict, words: list[dict]) -> dict:
    ln = {"start": words[0]["start"], "end": words[-1]["end"], "words": words}
    return {"op": "update", "ids": [c["id"]], "set": {"lines": [ln], "name": " ".join(w["text"] for w in words)}}


def set_text_ops(tl: dict, clip_id: str, text: str) -> list[dict]:
    """Thay chữ một câu; chia đều thời gian câu cho các chữ mới."""
    c = next((x for x in _lyric_clips(tl) if x["id"] == clip_id), None)
    toks = text.split()
    if not c or not toks:
        return []
    old = [w for ln in c["lines"] for w in ln.get("words", [])]
    a = old[0]["start"] if old else c["lines"][0]["start"]
    b = old[-1]["end"] if old else c["lines"][0]["end"]
    if len(toks) == len(old):  # cùng số chữ -> giữ nguyên thời gian từng chữ
        words = [dict(w, text=t) for w, t in zip(old, toks)]
    else:
        k = (b - a) / len(toks)
        words = [{"text": t, "start": round(a + i * k, 3), "end": round(a + (i + 1) * k, 3)} for i, t in enumerate(toks)]
    return [_line_update(c, words)]


def fix_lyrics_ops(job_id: str, tl: dict, ref_text: str = "") -> dict:
    """Research lời chuẩn (hoặc dùng lời người dùng đưa), đối chiếu với phụ đề hiện tại và sửa chữ sai."""
    from musicvideo import lyrics as lyr, lyrics_lookup
    clips = _lyric_clips(tl)
    if not clips:
        return {"reply": "Timeline chưa có phụ đề lời để sửa.", "ops": []}
    rec = [[dict(w) for ln in c["lines"] for w in ln.get("words", [])] for c in clips]
    heard = " ".join(w["text"] for line in rec for w in line)
    src = "lời bạn đưa"
    if not ref_text.strip():
        d = job_dir(job_id)
        f = d / "lyrics_input.txt"
        if f.exists():
            ref_text, src = f.read_text(encoding="utf-8"), "lời đã dán khi tạo video"
        else:
            meta = read_meta(d)
            ref = lyrics_lookup.find_reference(heard, meta.get("songTitle") or meta.get("title", ""), meta.get("subtext", ""))
            if not ref:
                return {"reply": "Đã research nhưng không tìm được lời chuẩn khớp với bài này — "
                                 "hãy dán lời đúng vào ô AI (vd: \"sửa phụ đề theo lời: ...\").", "ops": []}
            ref_text, src = ref["text"], f'{ref["source"]} (khớp {ref["score"]:.0%})'
            (d / "lyrics_reference.txt").write_text(f"# {src}\n{ref_text}", encoding="utf-8")
    fixed, n = lyr.correct_with_reference(rec, ref_text, max_fix=12, rebreak=False)
    ops = [_line_update(c, ws) for c, ws, old in zip(clips, fixed, rec)
           if ws and [w["text"] for w in ws] != [w["text"] for w in old]]
    if not n or not ops:
        return {"reply": f"Đã đối chiếu với {src}: phụ đề đã khớp, không có chữ nào cần sửa.", "ops": []}
    return {"reply": f"Đã sửa {n} chữ theo {src}.", "ops": ops}


def _arg(args: list, flag: str, default: str = "") -> str:
    return str(args[args.index(flag) + 1]) if flag in args and args.index(flag) + 1 < len(args) else default


def resync_lyrics_ops(job_id: str, tl: dict) -> dict:
    """Nghe lại giọng hát (Whisper) để tạo lại thời gian phụ đề, rồi sửa chữ theo lời chuẩn; giữ kiểu chữ."""
    from musicvideo import audio as aud, lyrics as lyr
    d = job_dir(job_id)
    old = [c for c in tl.get("clips", []) if c.get("type") == "lyrics"]
    song = next((c for c in tl.get("clips", []) if c.get("type") == "audio" and c.get("src")), None)
    if not song or not (PUBLIC_DIR / song["src"]).is_file():
        return {"reply": "Không tìm thấy file bài hát trong timeline để nghe lại.", "ops": []}
    wav = d / "audio16k.wav"
    if not (wav.exists() and wav.stat().st_size > 0):
        aud.to_wav(PUBLIC_DIR / song["src"], wav)
    args = read_meta(d).get("args") or []
    ref, f = "", d / "lyrics_input.txt"
    if f.exists():
        ref = f.read_text(encoding="utf-8")
    elif (d / "lyrics_reference.txt").exists():
        ref = re.sub(r"^#.*\n", "", (d / "lyrics_reference.txt").read_text(encoding="utf-8"), count=1)
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):  # console Windows cp1252 không in được tiếng Việt
        words = lyr.transcribe(wav, _arg(args, "--whisper-model", "small"), _arg(args, "--lang") or None,
                               lyr.lyric_hint(ref) if f.exists() else "")
        if ref.strip():
            words, _ = lyr.correct_with_reference(words, ref, audio=wav)
    shift = float(song.get("start") or 0) - float(song.get("in") or 0)
    lines = []
    for ln in lyr.to_lines(words):
        ws = [dict(w, start=round(w["start"] + shift, 3), end=round(w["end"] + shift, 3)) for w in ln["words"]]
        if ws and ws[-1]["end"] > ws[0]["start"] and ws[-1]["end"] > 0:
            lines.append({"start": ws[0]["start"], "end": ws[-1]["end"], "words": ws})
    if not lines:
        return {"reply": "Nghe lại nhưng không nhận được lời nào – giữ nguyên phụ đề cũ.", "ops": []}
    (d / "lyrics.json").write_text(json.dumps(lyr.to_lines(words), ensure_ascii=False, indent=1), encoding="utf-8")
    base = old[0] if old else {"track": "t2", "subtitle": {}}
    keep = {k: v for k, v in base.items() if k not in ("id", "start", "dur", "in", "name", "lines", "track")}
    ops = [{"op": "delete", "ids": [c["id"] for c in old]}] if old else []
    for ln in lines:
        ops.append({"op": "add", "clip": {**keep, "track": base.get("track", "t2"), "type": "lyrics",
                                          "start": ln["start"], "dur": round(ln["end"] - ln["start"], 3), "in": ln["start"],
                                          "name": " ".join(w["text"] for w in ln["words"]), "lines": [ln]}})
    scene_ops = align_scenes_ops(tl, [(ln["start"], ln["end"]) for ln in lines])
    msg = f"Đã nghe lại giọng hát và tạo lại thời gian cho {len(lines)} câu phụ đề"
    msg += f", co kéo {len(scene_ops)} cảnh video cho điểm chuyển cảnh rơi vào khoảng nghỉ giữa câu." if scene_ops else "."
    return {"reply": msg, "ops": ops + scene_ops}


def reorder_ops(tl: dict, ids: list) -> list[dict]:
    """Xếp lại các clip (cùng track) liền nhau theo thứ tự mới, giữ độ dài từng clip."""
    by = {c.get("id"): c for c in tl.get("clips", [])}
    cs = [by[i] for i in ids if i in by]
    if len(cs) < 2:
        return []
    cs = [c for c in cs if c.get("track") == cs[0].get("track")]
    t, out = min(c["start"] for c in cs), []
    for c in cs:
        out.append({"op": "update", "ids": [c["id"]], "set": {"start": round(t, 3)}})
        t += c["dur"]
    return out


def align_scenes_ops(tl: dict, lines: list[tuple[float, float]], min_len: float = 1.2) -> list[dict]:
    """Giống alignScenesToLyrics của Editor: dời điểm nối cảnh rơi giữa câu hát ra khoảng nghỉ gần nhất."""
    lines = sorted(lines)
    main = next((t for t in tl.get("tracks", []) if t.get("kind") == "main"), None)
    vs = sorted((c for c in tl.get("clips", []) if main and c.get("track") == main.get("id")), key=lambda c: c.get("start", 0))
    if not lines or len(vs) < 2:
        return []
    end = vs[-1]["start"] + vs[-1]["dur"]
    cuts = [c["start"] for c in vs[1:]]
    gaps = []
    for i, (a, _) in enumerate(lines):
        lo = lines[i - 1][1] if i else 0.0
        if a >= lo - 0.05:
            gaps.append(min(a, max(lo, min((lo + a) / 2, a - 0.2))))
    gaps.append(lines[-1][1] + 0.2)
    in_line = lambda t: any(a + 0.05 < t < b - 0.05 for a, b in lines)
    moved = 0
    for i in [*range(len(cuts)), *reversed(range(len(cuts)))]:
        if not in_line(cuts[i]):
            continue
        prev = cuts[i - 1] if i else vs[0]["start"]
        nxt = cuts[i + 1] if i + 1 < len(cuts) else end
        ok = sorted((g for g in gaps if g - prev >= min_len and nxt - g >= min_len), key=lambda g: abs(g - cuts[i]))
        if ok:
            cuts[i], moved = ok[0], moved + 1
    if not moved:
        return []
    b = [vs[0]["start"], *cuts, end]
    out = []
    for i, c in enumerate(vs):
        st, du = round(b[i], 3), round(max(0.1, b[i + 1] - b[i]), 3)
        if abs(st - c["start"]) > 1e-3 or abs(du - c["dur"]) > 1e-3:
            out.append({"op": "update", "ids": [c["id"]], "set": {"start": st, "dur": du}})
    return out


@app.post("/api/jobs/{job_id}/fix-lyrics")
def fix_lyrics(job_id: str, body: dict):
    tl = body.get("timeline")
    if not isinstance(tl, dict):
        raise HTTPException(400, "Thiếu timeline")
    from musicvideo import llm
    try:
        with llm.scope(job_id):
            return fix_lyrics_ops(job_id, tl, str(body.get("lyrics") or ""))
    except llm.Cancelled:
        raise HTTPException(499, "Đã huỷ lệnh AI")


TRANSITIONS = ["none", "dissolve-zoom", "blur-dissolve", "soft-push", "light-leak", "fade", "fadeblack", "fadewhite",
               "flash", "slide-left", "slide-right", "slide-up", "slide-down", "wipe-left", "wipe-right", "wipe-up",
               "wipe-down", "circle", "zoom-in", "zoom-out", "blur", "spin", "whip-left", "whip-right", "zoom-blur",
               "glitch", "flip", "cube-left", "diamond", "split", "diag", "burn", "shake"]


def _filter_presets() -> list[str]:
    try:
        src = (REMOTION_DIR / "src" / "colorFilter.tsx").read_text(encoding="utf-8")
        return re.findall(r"^\s*([a-z0-9]+): \{name:", src, re.M)
    except OSError:
        return []


def _set_key(o: dict, key: str, v):
    *ps, last = key.split(".")
    for p in ps:
        if not isinstance(o.get(p), dict):
            o[p] = {}
        o = o[p]
    o[last] = v


def apply_ai_ops(tl: dict, ops: list) -> int:
    """Áp thao tác AI lên timeline ở server (giống applyAIOps của Editor) – dùng cho trang chủ."""
    n = 0
    clips = tl.setdefault("clips", [])
    tracks = tl.setdefault("tracks", [])
    by_id = {c.get("id"): c for c in clips}
    ok_tr = set(TRANSITIONS)

    def new_track(name: str | None) -> dict:
        t = {"id": "k" + _uid(), "kind": "mixed",
             "name": name or f"Track {sum(1 for x in tracks if x.get('kind') == 'mixed') + 1}"}
        tracks.insert(0, t)
        return t

    for o in ops:
        kind = o.get("op")
        targets = [by_id[i] for i in (o.get("ids") or ([o["id"]] if o.get("id") else [])) if i in by_id]
        if kind == "track" and isinstance(o.get("set"), dict):
            t = next((x for x in tracks if x.get("id") == o.get("id")), None)
            if t:
                t.update({k: v for k, v in o["set"].items() if k in ("hidden", "muted", "locked", "name")})
                n += 1
        elif kind == "update" and isinstance(o.get("set"), dict):
            m = o.get("media")
            if isinstance(m, dict) and str(m.get("src", "")).startswith("clips/"):
                media = tl.setdefault("media", [])
                if not any(x.get("src") == m["src"] for x in media):
                    media.append(m)
            for c in targets:
                for k, v in o["set"].items():
                    if k != "id":
                        _set_key(c, k, v)
                if isinstance(c.get("transition"), dict) and c["transition"].get("type") not in ok_tr:
                    c["transition"]["type"] = "fade"
                n += 1
        elif kind == "delete":
            gone = {c["id"] for c in targets}
            clips[:] = [c for c in clips if c.get("id") not in gone]
            by_id = {c.get("id"): c for c in clips}
            n += len(gone)
        elif kind in ("add", "add_media") and isinstance(o.get("clip"), dict):
            if kind == "add_media":
                m = o.get("media") or {}
                if m.get("type") != "video" or not str(m.get("src", "")).startswith("clips/"):
                    continue
                media = tl.setdefault("media", [])
                if not any(x.get("src") == m["src"] for x in media):
                    media.append(m)
            c = dict(o["clip"])
            name = c.pop("trackName", None)
            t = next((x for x in tracks if x.get("id") == c.get("track")), None) \
                or (name and next((x for x in tracks if x.get("name") == name), None))
            if not t or (t.get("kind") == "main" and c.get("type") not in ("video", "image")):
                t = new_track(name)
            c = {"start": 0, "dur": 3, **c, "track": t["id"], "id": _uid()}
            clips.append(c)
            by_id[c["id"]] = c
            n += 1
        elif kind == "timeline" and isinstance(o.get("set"), dict):
            for k, v in o["set"].items():
                if k not in ("filter", "width", "height", "background"):
                    continue
                if k == "filter" and isinstance(v, dict):
                    v = {**(tl.get("filter") or {}), **v}
                    for f in ("brightness", "contrast", "saturation", "temperature", "tint", "vignette", "fade", "hue"):
                        x = v.get(f)
                        if isinstance(x, (int, float)) and x and abs(x) <= 1:
                            v[f] = round(x * 100)
                tl[k] = v
                n += 1
    return n


CHAT_KEEP = 200  # số tin nhắn giữ lại trong hội thoại AI mỗi dự án
AI_IMG_RE = re.compile(r"^[a-z0-9]{6,32}\.(jpg|png|webp)$")


def _ai_image_path(job_id: str, name: str) -> Path:
    if not AI_IMG_RE.match(name):
        raise HTTPException(400, "Tên ảnh không hợp lệ")
    return job_dir(job_id) / "ai_images" / name


@app.post("/api/jobs/{job_id}/ai-image")
async def upload_ai_image(job_id: str, file: UploadFile = File(...)):
    """Ảnh người dùng dán/kéo vào khung chat AI (chụp chỗ lỗi) -> lưu trong dự án để AI xem."""
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}.get(file.content_type or "")
    if not ext:
        raise HTTPException(400, "Chỉ nhận ảnh JPG, PNG hoặc WEBP")
    data = await file.read()
    if len(data) > 15_000_000:
        raise HTTPException(400, "Ảnh quá lớn (tối đa 15 MB)")
    name = f"{secrets.token_hex(8)}.{ext}"
    p = _ai_image_path(job_id, name)
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(data)
    return {"name": name}


@app.get("/api/jobs/{job_id}/ai-image/{name}")
def get_ai_image(job_id: str, name: str):
    p = _ai_image_path(job_id, name)
    if not p.exists():
        raise HTTPException(404, "Không có ảnh")
    return FileResponse(p)


def _chat_file(d: Path) -> Path:
    return d / "ai_chat.json"


def _chat_read(d: Path) -> list:
    try:
        return json.loads(_chat_file(d).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _chat_add(d: Path, *msgs: dict):
    chat = _chat_read(d) + [{"who": m["who"], "text": str(m.get("text") or "")[:4000], "at": time.time(),
                             **({"images": [n for n in m["images"][:6] if AI_IMG_RE.match(str(n))]}
                                if isinstance(m.get("images"), list) and m["images"] else {})}
                            for m in msgs if m.get("who") in ("me", "ai", "ai err") and (m.get("text") or m.get("images"))]
    _chat_file(d).write_text(json.dumps(chat[-CHAT_KEEP:], ensure_ascii=False), encoding="utf-8")


@app.get("/api/jobs/{job_id}/ai-chat")
def get_ai_chat(job_id: str):
    return _chat_read(job_dir(job_id))


@app.post("/api/jobs/{job_id}/ai-chat")
def add_ai_chat(job_id: str, body: dict):
    _chat_add(job_dir(job_id), *[m for m in body.get("messages", []) if isinstance(m, dict)])
    return {"ok": True}


@app.delete("/api/jobs/{job_id}/ai-chat")
def clear_ai_chat(job_id: str):
    _chat_file(job_dir(job_id)).unlink(missing_ok=True)
    shutil.rmtree(job_dir(job_id) / "ai_images", ignore_errors=True)
    return {"ok": True}


def _ai_undo_file(d: Path) -> Path:
    return d / "timeline.ai-undo.json"


@app.post("/api/jobs/{job_id}/ai-apply")
def ai_apply(job_id: str, body: dict):
    """Trang chủ: sửa timeline đã lưu bằng câu lệnh (hoặc tra & sửa lời), lưu lại và giữ 1 bản để khôi phục."""
    d = job_dir(job_id)
    if status_of(job_id, d) == "running":
        raise HTTPException(409, "Dự án đang chạy")
    tl = get_timeline(job_id)
    before = json.dumps(tl, ensure_ascii=False)
    text = str(body.get("prompt") or "").strip()
    me = {"who": "me", "text": ("🔎 Tra & sửa lời phụ đề" + (" theo lời đã dán" if text else "")) if body.get("fixLyrics") else text}
    from musicvideo import llm
    try:
        if body.get("fixLyrics"):
            with llm.scope(job_id):
                r = fix_lyrics_ops(job_id, tl, text)
        else:
            r = ai_edit(job_id, {"prompt": text, "timeline": tl, "presets": _filter_presets(), "transitions": TRANSITIONS})
    except llm.Cancelled:
        _chat_add(d, me, {"who": "ai err", "text": "⏹ Đã huỷ lệnh AI"})
        raise HTTPException(499, "Đã huỷ lệnh AI")
    except HTTPException as e:
        _chat_add(d, me, {"who": "ai err", "text": ("⏹ " if e.status_code == 499 else "⚠ ") + str(e.detail)})
        raise
    n, post, notes = 0, [], []
    for o in r.get("ops") or []:
        if o.get("op") != "studio":
            n += apply_ai_ops(tl, [o])
        elif o.get("cmd") in ("export", "share"):
            post.append(o)
        elif o.get("cmd") == "align_scenes":
            n += apply_ai_ops(tl, align_scenes_ops(tl, [(c["start"], c["start"] + c["dur"]) for c in tl.get("clips", [])
                                                         if c.get("type") == "lyrics"]))
        elif o.get("cmd") == "reorder":
            n += apply_ai_ops(tl, reorder_ops(tl, o.get("ids") or []))
        else:
            notes.append(str(o.get("cmd")))
    if n:
        _ai_undo_file(d).write_text(before, encoding="utf-8")
        put_timeline(job_id, tl)
    reply = (r.get("reply") or "Xong.") + (f" ({n} thay đổi)" if n else "")
    if notes:
        reply += f" Lệnh {', '.join(notes)} chỉ chạy trong Studio – bấm Mở Studio rồi gửi lại lệnh."
    exp = next((o for o in post if o.get("cmd") == "export"), None)
    share = any(o.get("cmd") == "share" for o in post)
    if exp:
        opts = {k: exp[k] for k in ("height", "quality", "fps", "format", "speed", "abr", "name") if exp.get(k) not in (None, "") and not (exp.get(k) == 0 and exp.get("preset"))}
        preset = {"tiktok": {"height": 1080, "quality": "high", "fps": 30}, "youtube": {"height": 1080, "quality": "best"},
                  "reels": {"height": 1080, "quality": "medium", "fps": 30}, "zalo": {"height": 720, "quality": "low", "fps": 30}}
        export_timeline(job_id, {"timeline": tl, "options": {"format": "mp4", **preset.get(exp.get("preset"), {}), **opts}})
        reply += " Đang xuất video…"
    if share:
        reply += " Bấm ⋯ > 📤 Đăng lên mạng xã hội để xác nhận đăng" + (" khi xuất xong." if exp else ".")
    _chat_add(d, me, {"who": "ai", "text": "✓ " + reply})
    return {"reply": reply, "changes": n, "canUndo": _ai_undo_file(d).exists(), "chat": _chat_read(d)}


@app.post("/api/jobs/{job_id}/ai-undo")
def ai_undo(job_id: str):
    d = job_dir(job_id)
    f = _ai_undo_file(d)
    if not f.exists():
        raise HTTPException(404, "Không còn bản nào để khôi phục")
    put_timeline(job_id, json.loads(f.read_text(encoding="utf-8")))
    f.unlink()
    _chat_add(d, {"who": "ai", "text": "↺ Đã khôi phục về trước lần sửa bằng AI gần nhất."})
    return {"ok": True, "chat": _chat_read(d)}


@app.post("/api/jobs/{job_id}/export-saved")
def export_saved(job_id: str):
    """Trang chủ: xuất MP4 từ timeline đã lưu (chỉnh sửa trong Editor hoặc bằng AI)."""
    return export_timeline(job_id, {"timeline": get_timeline(job_id), "options": {"format": "mp4"}})


@app.post("/api/jobs/{job_id}/media")
async def upload_media(job_id: str, file: UploadFile = File(...)):
    job_dir(job_id)
    name = file.filename or "file"
    try:
        name = name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    ext = Path(name).suffix.lower()
    if ext not in MEDIA_EXT:
        raise HTTPException(400, "Định dạng không hỗ trợ")
    folder = PUBLIC_DIR / "jobs" / job_id / "media"
    folder.mkdir(parents=True, exist_ok=True)
    fn = f"{slugify(Path(name).stem)[:40]}-{secrets.token_hex(2)}{ext}"
    with open(folder / fn, "wb") as out:
        while chunk := await file.read(1 << 20):
            out.write(chunk)
    return {"id": _uid(), "name": name, "src": f"jobs/{job_id}/media/{fn}", "type": MEDIA_EXT[ext]}


def _reup_hash(d: Path) -> str:
    """Dấu nội dung dự án Reup Douyin (bỏ các trường chỉ thay đổi khi lưu) -> biết đã sửa sau lần chuyển hay chưa."""
    import hashlib
    p = json.loads((d / "project.json").read_text(encoding="utf-8"))
    keep = {k: p.get(k) for k in ("segments", "covers", "clips", "overlays", "sfx", "texts", "style", "settings", "speakers", "canvas", "hide_subs")}
    return hashlib.md5(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@app.post("/api/reup/{pid}/studio")
def reup_to_studio(pid: str, body: dict | None = None):
    """Mở dự án Reup Douyin trong Studio chung: chuyển sang timeline (1 lần; lần sau mở lại đúng dự án Studio đó).
    body.fresh = true -> chuyển lại từ đầu thành dự án Studio mới."""
    from apps.reup.backend.config import PROJECTS as RP_DIR
    from server import reup_bridge
    if not re.fullmatch(r"[a-z0-9]{4,40}", pid) or not (RP_DIR / pid / "project.json").exists():
        raise HTTPException(404, "Không có dự án Reup Douyin này")
    if not (body or {}).get("fresh"):
        for f in OUTPUT_DIR.glob("*/job.json"):
            try:
                m = json.loads(f.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if m.get("reup") == pid and (f.parent / "timeline.json").exists():
                stale = m.get("reupHash") != _reup_hash(RP_DIR / pid)
                return {"id": f.parent.name, "existing": True, "stale": stale}
    name = json.loads((RP_DIR / pid / "project.json").read_text(encoding="utf-8")).get("name") or pid
    job_id = f"{slugify(name)[:40] or 'reup'}-{secrets.token_hex(2)}"
    d = OUTPUT_DIR / job_id
    d.mkdir(parents=True, exist_ok=True)
    try:
        tl, notes = reup_bridge.to_timeline(pid, PUBLIC_DIR, job_id)
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(500, f"Chuyển dự án lỗi: {e}")
    write_meta(d, {"id": job_id, "title": name[:120], "created": time.time(), "status": "done", "kind": "edit", "reup": pid,
                   "reupHash": _reup_hash(RP_DIR / pid)})
    (d / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
    return {"id": job_id, "notes": notes}


def _saved_tl(d: Path) -> dict:
    f = d / "timeline.json"
    if not f.exists():
        raise HTTPException(404, "Dự án chưa có timeline")
    return json.loads(f.read_text(encoding="utf-8"))


@app.post("/api/jobs/{job_id}/erase")
def studio_erase(job_id: str):
    """Áp các lớp "Xoá chữ" lên file video bên dưới (vẽ lại nền). Đọc timeline đã lưu, ghi lại, trả timeline mới."""
    from server import studio_fx
    d = job_dir(job_id)
    tl = _saved_tl(d)
    try:
        n = studio_fx.apply_erase(PUBLIC_DIR, job_id, tl)
    except Exception as e:
        raise HTTPException(500, f"Xoá chữ lỗi: {e}")
    (d / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
    return {"timeline": tl, "clips": n}


@app.post("/api/jobs/{job_id}/onscreen")
def studio_onscreen(job_id: str, body: dict):
    from server import studio_fx
    d = job_dir(job_id)
    try:
        studio_fx.onscreen_start(PUBLIC_DIR, job_id, _saved_tl(d), str(body.get("clip", "")), str(body.get("mode") or "zh-vi"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.get("/api/jobs/{job_id}/onscreen")
def studio_onscreen_status(job_id: str):
    from server import studio_fx
    return studio_fx.ONSCREEN.get(job_id) or {"running": False}


@app.post("/api/jobs/{job_id}/clip-fx")
def studio_clip_fx(job_id: str, body: dict):
    from server import studio_fx
    job_dir(job_id)
    fx = str(body.get("fx"))
    if fx not in {"reverse", "hflip", "vflip", "frame"}:
        raise HTTPException(400, "Hiệu ứng không hợp lệ")
    src = str(body.get("src", ""))
    if ".." in src or src.startswith(("/", "\\")) or ":" in src:
        raise HTTPException(400, "Đường dẫn không hợp lệ")
    try:
        if fx == "frame":
            return studio_fx.frame(PUBLIC_DIR, job_id, src, float(body.get("t") or 0))
        return studio_fx.clip_fx(PUBLIC_DIR, job_id, src, float(body.get("in") or 0), max(float(body.get("span") or 0), 0.05), fx)
    except Exception as e:
        raise HTTPException(500, f"Xử lý video lỗi: {e}")


@app.post("/api/reup-translate")
def reup_translate(body: dict):
    """Studio: dịch lại 1 câu phụ đề từ câu gốc (cùng bộ dịch của Reup Douyin)."""
    from apps.reup.backend import translate as RT
    from apps.reup.backend.config import MODES
    src = str(body.get("src", "")).strip()[:2000]
    if not src:
        raise HTTPException(400, "Không có câu gốc để dịch")
    mode = MODES.get(body.get("mode")) or MODES["zh-vi"]
    seg = {"id": 1, "src": src, "start": 0, "end": max(float(body.get("sec") or 2), 0.3), "speaker": body.get("speaker")}
    try:
        RT.translate_segments([seg], mode, title=str(body.get("title", ""))[:300])
    except Exception as e:
        raise HTTPException(500, f"Dịch lỗi: {e}")
    return {"dst": seg.get("dst", ""), "emotion": seg.get("emotion", "neutral")}


@app.post("/api/jobs/{job_id}/tts")
def studio_tts(job_id: str, body: dict):
    """Studio: đọc 1 đoạn chữ / phụ đề thành giọng (dùng chung bộ giọng của Reup Douyin) -> file âm thanh trong media dự án."""
    job_dir(job_id)
    from apps.reup.backend import media as RM, tts as RT
    text = str(body.get("text", "")).strip()[:3000]
    if not RT.strip_tags(text):
        raise HTTPException(400, "Không có chữ để đọc")
    voice = str(body.get("voice") or "vieneu:Hải Đăng")
    emo = str(body.get("emotion") or "neutral")
    rate = max(-50, min(100, int(body.get("rate") or 0)))
    folder = PUBLIC_DIR / "jobs" / job_id / "media"
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"tts-{secrets.token_hex(3)}"
    raw = folder / f"{stem}_src.{RT.EXT.get(voice.partition(':')[0], 'mp3')}"
    out = folder / f"{stem}.wav"
    try:
        RT.synth(text if voice.startswith("vieneu:") else RT.strip_tags(text), voice, raw, emo, rate)
        RM.to_wav(raw, out, sr=44100)
    except Exception as e:
        raise HTTPException(500, f"Đọc giọng lỗi: {e}")
    finally:
        raw.unlink(missing_ok=True)
    dur = round(RM.wav_duration(out), 3)
    name = "🔊 " + RT.strip_tags(text)[:40]
    return {"id": _uid(), "name": name, "src": f"jobs/{job_id}/media/{out.name}", "type": "audio", "duration": dur}


EXPORTS = EXPORTS_DIR
CRF = {"low": 28, "medium": 23, "high": 20, "best": 17}
X264 = {"fast": "superfast", "balanced": "veryfast", "small": "medium"}


def _render_public(d: Path, tl: dict) -> Path:
    """Thư mục public tối giản chỉ chứa file dự án này dùng (hardlink, không tốn dung lượng).
    Remotion chép nguyên thư mục public (hàng trăm MB của mọi dự án) mỗi lần render -> rất chậm."""
    pub = d / "render-public"
    shutil.rmtree(pub, ignore_errors=True)
    srcs = {m.get("src") for m in tl.get("media", [])} | {c.get("src") for c in tl.get("clips", [])}
    root = PUBLIC_DIR.resolve()
    for src in filter(None, srcs):
        f = (PUBLIC_DIR / src).resolve()
        if not isinstance(src, str) or root not in f.parents or not f.is_file():
            continue
        dst = pub / src
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(f, dst)
        except OSError:  # khác ổ đĩa / không hỗ trợ hardlink
            shutil.copy2(f, dst)
    pub.mkdir(exist_ok=True)
    return pub


def _safe_name(name: str) -> str:
    """Tên file an toàn cho Windows & link tải (bỏ # ? % ...), giữ tiếng Việt."""
    name = re.sub(r"""[\\/:*?"<>|#%&{}$!'@+`=]""", "", name).strip(" .")
    return re.sub(r"\s+", " ", name)[:80] or "video"


@app.post("/api/jobs/{job_id}/export")
def export_timeline(job_id: str, body: dict):
    """Lưu timeline rồi render bằng composition Timeline của Remotion -> exports/<tên>.<đuôi>."""
    d = job_dir(job_id)
    if status_of(job_id, d) == "running":
        raise HTTPException(409, "Dự án đang chạy")
    tl = body.get("timeline", body)
    o = body.get("options") or {}
    if not tl.get("clips"):
        raise HTTPException(400, "Timeline trống")
    put_timeline(job_id, tl)
    restore_clips(_tl_srcs(tl))

    fmt = o.get("format", "mp4") if o.get("format") in {"mp4", "hevc", "webm", "mp3"} else "mp4"
    codec, ext = {"mp4": ("h264", ".mp4"), "hevc": ("h265", ".mp4"), "webm": ("vp8", ".webm"), "mp3": ("mp3", ".mp3")}[fmt]
    render_tl = dict(tl)
    if int(o.get("fps") or 0) in {24, 25, 30, 50, 60}:
        render_tl["fps"] = int(o["fps"])
    h = int(o.get("height") or 0)
    if codec != "mp3" and h and h != min(tl["width"], tl["height"]):
        # render thẳng ở cỡ đích (cạnh chẵn) -> không phải mã hoá lần 2 bằng ffmpeg
        k = h / min(tl["width"], tl["height"])
        render_tl["outWidth"] = max(2, round(tl["width"] * k / 2) * 2)
        render_tl["outHeight"] = max(2, round(tl["height"] * k / 2) * 2)
    (d / "timeline.render.json").write_text(json.dumps(render_tl, ensure_ascii=False), encoding="utf-8")

    flags = [f"--codec={codec}", "--timeout=120000"]
    if codec != "mp3":
        flags.append(f"--crf={CRF.get(o.get('quality'), 20) + (6 if codec == 'vp8' else 0)}")
        if codec == "h264":
            flags.append(f"--x264-preset={X264.get(o.get('speed'), 'veryfast')}")
    if int(o.get("abr") or 0) in {128, 192, 320}:
        flags.append(f"--audio-bitrate={int(o['abr'])}k")
    rg = o.get("range")
    if isinstance(rg, list) and len(rg) == 2:  # chỉ xuất một đoạn (giây) -> --frames=đầu-cuối (tính cả khung cuối)
        try:
            fr = render_tl.get("fps") or tl.get("fps") or 30
            a, b = max(0, round(float(rg[0]) * fr)), round(float(rg[1]) * fr) - 1
            if b > a:
                flags.append(f"--frames={a}-{b}")
        except (TypeError, ValueError):
            pass

    EXPORTS.mkdir(exist_ok=True)
    base = _safe_name(o.get("name") or read_meta(d).get("exportName") or read_meta(d).get("title") or job_id)
    out, n = EXPORTS / f"{base}{ext}", 2
    while out.exists():
        out, n = EXPORTS / f"{base} ({n}){ext}", n + 1

    from musicvideo import render_tmp
    render_tmp.clean_leftovers(TEMP_DIR)
    if shutil.disk_usage(TEMP_DIR).free < 2 << 30:
        raise HTTPException(507, f"Ổ chứa dữ liệu app ({TEMP_DIR.anchor}) còn dưới 2 GB trống, render sẽ lỗi giữa chừng. "
                                 "Hãy giải phóng dung lượng hoặc đặt AI_MUSIC_VIDEO_DATA_DIR trong file .env sang ổ khác.")
    log = open(d / "log.txt", "a", encoding="utf-8")
    log.write(f"\n===== {time.strftime('%H:%M:%S')} Xuất video từ Editor -> {out.name} =====\n")
    log.flush()
    tmp = d / f"export.rendering{ext}"
    pub = _render_public(d, tl)
    r = f'npx remotion render src/index.ts Timeline "{tmp}" --props="{d / "timeline.render.json"}" --public-dir="{pub}" {" ".join(flags)}'
    # Remotion đôi khi lỗi ngẫu nhiên 'No frame found at position' (thường ngay ở vài chục khung đầu) dù clip vẫn tốt
    # -> tự thử lại: lần 2 giữ nguyên số luồng, lần 3 giảm luồng cho bộ đọc frame ổn định hơn.
    retry = "echo. & echo [!] Render loi, tu thu lai..."  # ASCII: cmd.exe ghi log bằng code page hệ thống
    cmd = f'({r} || ({retry} & {r}) || ({retry} & {r} --concurrency=2))'
    # Xuất nhanh bằng FFmpeg khi timeline không có hiệu ứng đặc biệt (lỗi -> tự rơi về Remotion ở trên)
    from server import fast_export
    part = [float(x) for x in rg] if any("--frames" in f for f in flags) else None
    why = "định dạng" if codec != "h264" else fast_export.eligible(fast_export.cut(tl, *part) if part else tl)
    if o.get("engine") != "remotion" and not why:
        spec = d / "fast_export.json"
        spec.write_text(json.dumps({"timeline": str(d / "timeline.render.json"), "public": str(pub), "work": str(d / "fast"),
                                    "out": str(tmp), "remotion": str(REMOTION_DIR), "range": part, "opts": {
                                        "outWidth": render_tl.get("outWidth"), "outHeight": render_tl.get("outHeight"),
                                        "abr": f"{int(o.get('abr') or 192)}k",
                                        "enc": ["-c:v", "libx264", "-preset", X264.get(o.get("speed"), "veryfast"),
                                                "-crf", str(CRF.get(o.get("quality"), 20))]}}), encoding="utf-8")
        cmd = f'("{sys.executable}" -X utf8 "{Path(__file__).with_name("fast_export.py")}" "{spec}" || {cmd})'
    log.write(f"[export] {'FFmpeg xuất nhanh' if not why else 'Remotion (' + why + ')'}\n")
    log.flush()
    cmd += f' && move /Y "{tmp}" "{out}" && rmdir /S /Q "{d / "render-public"}"'

    if codec == "h264" and not part:  # bản H.264 đầy đủ cũng làm video chính của dự án (trang chủ xem/tải được); xuất một đoạn thì không
        cmd += f' && copy /Y "{out}" "{d / "video.mp4"}"'
    gen_ids.discard(job_id)
    procs[job_id] = subprocess.Popen(cmd, cwd=REMOTION_DIR, shell=True, stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=NO_WINDOW)
    meta = read_meta(d)
    meta.pop("exportCancelled", None)
    meta.update(status="running", exporting={"prev": meta.get("lastExport")}, lastExport=out.name, exportName=base)
    write_meta(d, meta)
    return {"ok": True, "file": out.name}


CLEANUP_GLOBS = ("audio16k.wav", "timeline.render.json", "export.rendering.*", "export.scaled.*", "*.before-*.json")
LOG_KEEP = 200_000  # byte giữ lại ở cuối mỗi file log


@app.post("/api/jobs/{job_id}/cleanup")
def cleanup_job(job_id: str):
    """Xoá file tạm không còn dùng sau khi xuất (giữ video, timeline, lời) và cắt bớt log dài."""
    d = job_dir(job_id)
    if status_of(job_id, d) == "running":
        return {"freed": 0}
    freed = 0
    shutil.rmtree(d / "render-public", ignore_errors=True)
    for pat in CLEANUP_GLOBS:
        for f in d.glob(pat):
            if f.is_file():
                freed += f.stat().st_size
                f.unlink(missing_ok=True)
    for f in [*d.glob("*.log"), d / "log.txt"]:
        if f.is_file() and f.stat().st_size > LOG_KEEP:
            data = f.read_bytes()
            freed += len(data) - LOG_KEEP
            f.write_bytes(data[-LOG_KEEP:])
    return {"freed": freed}


def _last_export(job_id: str) -> Path:
    name = read_meta(job_dir(job_id)).get("lastExport")
    f = EXPORTS / name if name else None
    if not f or not f.exists():
        raise HTTPException(404, "Chưa có file xuất")
    return f


@app.get("/api/jobs/{job_id}/export-file")
def export_file(job_id: str):
    f = _last_export(job_id)
    return FileResponse(f, filename=f.name)


@app.post("/api/jobs/{job_id}/open-export")
def open_export(job_id: str):
    """Mở Explorer và chọn sẵn file vừa xuất."""
    f = _last_export(job_id)
    subprocess.Popen(f'explorer /select,"{f}"')
    return {"ok": True}


# ---------- TikTok: kết nối & gửi video vào hộp nháp ----------
from server import tiktok  # noqa: E402
import threading  # noqa: E402

app.include_router(tiktok.router)
DEFAULT_TAGS = "#NhacHayMoiNgay #xh #music #chillout #bentarmusic"


@app.post("/api/tiktok/settings")
def tiktok_settings(body: dict):
    """Lưu Client Secret / Client Key (production) / hashtag mặc định vào .env."""
    for k, env in (("clientSecret", "TIKTOK_CLIENT_SECRET"), ("clientKey", "TIKTOK_CLIENT_KEY"), ("hashtags", "TIKTOK_HASHTAGS")):
        if k in body:
            v = str(body[k]).strip()[:300]
            _set_env(env, v or None)
    return {**tiktok.status(), "hashtags": os.environ.get("TIKTOK_HASHTAGS", DEFAULT_TAGS)}


@app.get("/api/tiktok/settings")
def tiktok_get_settings():
    load_env()
    return {**tiktok.status(), "hashtags": os.environ.get("TIKTOK_HASHTAGS", DEFAULT_TAGS)}


def _caption(meta: dict) -> str:
    title = re.sub(r"\.(wav|mp3|m4a|flac|ogg|aac)$", "", meta.get("songTitle") or meta.get("title") or "", flags=re.I).strip()
    return f"{title} {_merge_tags(os.environ.get('TIKTOK_HASHTAGS', DEFAULT_TAGS))}".strip()


CAPTION_PROMPT = """Bạn viết caption TikTok tiếng Việt cho một video nhạc.
Tên bài: {title}
Lời bài hát (tham khảo):
<<<
{lyrics}
>>>

Yêu cầu:
- Viết 1–2 câu ngắn (tổng dưới 150 ký tự), cảm xúc, tự nhiên như người thật đăng TikTok.
- Lấy ý từ tên bài và tinh thần lời bài hát, KHÔNG chép nguyên câu nào trong lời.
- Có thể dùng 1 emoji hợp cảm xúc. Không bao caption trong dấu ngoặc kép.
- Chọn thêm 2–4 hashtag hợp tâm trạng bài (tiếng Việt không dấu hoặc tiếng Anh, vd: #nhactamtrang #hoainiem #chill).
{variant}
Chỉ trả về JSON một dòng: {{"caption": "...", "hashtags": ["#a", "#b"]}}"""


def _lyrics_text(d: Path) -> str:
    """Lời bài: lời người dùng dán / lời research được / phụ đề trong timeline / props."""
    for name in ("lyrics_input.txt", "lyrics_reference.txt"):
        f = d / name
        if f.exists():
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
            text = "\n".join(l for l in lines if not l.startswith("#")).strip()
            if text:
                return text
    for name in ("timeline.json", "props.json"):
        try:
            data = json.loads((d / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if name == "timeline.json":
            lines = [ln for c in data.get("clips", []) if c.get("type") == "lyrics" for ln in c.get("lines", [])]
        else:
            lines = data.get("lines") or []
        text = "\n".join(" ".join(w.get("text", "") for w in ln.get("words", [])) for ln in lines).strip()
        if text:
            return text
    return ""


MAX_TAGS = 5  # TikTok hiện chỉ cho tối đa 5 hashtag mỗi video


def _cap_tags(text: str) -> str:
    """Giữ tối đa MAX_TAGS hashtag đầu tiên trong caption, bỏ phần dư."""
    n = 0

    def keep(m):
        nonlocal n
        n += 1
        return m.group(0) if n <= MAX_TAGS else ""
    out = re.sub(r"\s*#\w+", keep, text)
    return re.sub(r"[ \t]+\n", "\n", out).strip()


def _merge_tags(*groups) -> str:
    seen, out = set(), []
    for g in groups:
        for t in (g.split() if isinstance(g, str) else g):
            t = "#" + re.sub(r"[^\w]", "", str(t).lstrip("#"))
            if len(t) > 1 and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
    return " ".join(out[:MAX_TAGS])


@app.post("/api/jobs/{job_id}/tiktok/caption")
def ai_caption(job_id: str, body: dict | None = None):
    """AI viết 1–2 câu caption + hashtag từ tên bài và lời; luôn nối thêm hashtag cố định trong Cài đặt."""
    from musicvideo import llm
    d = job_dir(job_id)
    meta = read_meta(d)
    if not llm.available():
        raise HTTPException(400, "Chưa kết nối Claude CLI hay Codex CLI (⚙ Cài đặt → Dịch vụ AI) nên AI chưa viết được caption.")
    title = re.sub(r"\.(wav|mp3|m4a|flac|ogg|aac)$", "", meta.get("songTitle") or meta.get("title") or "", flags=re.I).strip()
    title = re.sub(r"\s*\(\d+s\)$", "", title)
    variant = "Viết một phiên bản KHÁC hẳn (góc nhìn, cảm xúc khác)." if (body or {}).get("again") else ""
    prompt = CAPTION_PROMPT.format(title=title or "(không rõ)", lyrics=_lyrics_text(d)[:1500] or "(không có lời)",
                                   variant=variant)
    try:
        out = llm.ask(prompt, effort="low", timeout=180)
    except Exception as e:
        raise HTTPException(500, f"AI lỗi: {e}")
    m = re.search(r"\{.*\}", out, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    cap = str(data.get("caption") or "").strip().strip('"').strip()
    if not cap:
        raise HTTPException(500, "AI trả lời không đúng định dạng — bấm Viết lại.")
    tags = _merge_tags(os.environ.get("TIKTOK_HASHTAGS", DEFAULT_TAGS), data.get("hashtags") or [])
    return {"caption": f"{cap}\n\n{tags}"}


@app.get("/api/jobs/{job_id}/tiktok")
def job_tiktok(job_id: str):
    meta = read_meta(job_dir(job_id))
    return {**(meta.get("tiktok") or {}), "caption": _cap_tags(meta.get("caption") or _caption(meta)), "saved": bool(meta.get("caption"))}


@app.post("/api/jobs/{job_id}/tiktok")
def send_tiktok(job_id: str, body: dict | None = None):
    d = job_dir(job_id)
    video = d / "video.mp4"
    if status_of(job_id, d) == "running":
        raise HTTPException(409, "Video đang render — đợi xong rồi gửi.")
    if not video.exists():
        raise HTTPException(400, "Dự án chưa có video — hãy xuất video trước.")
    cur = read_meta(d).get("tiktok") or {}
    if cur.get("state") in {"exporting", "starting", "uploading", "processing"} and time.time() - cur.get("at", 0) < 900:
        raise HTTPException(409, "Video này đang được gửi lên TikTok.")
    tiktok.access_token()  # báo lỗi ngay nếu chưa kết nối
    caption = _cap_tags(str((body or {}).get("caption", "")).strip()[:2200])

    def set_state(s: dict):
        m = read_meta(d)
        m["tiktok"] = {**s, "at": time.time()}
        if caption:
            m["caption"] = caption
        write_meta(d, m)

    def run():
        try:
            if _has_unexported_edits(d):
                set_state({"state": "exporting"})
                tl = json.loads((d / "timeline.json").read_text(encoding="utf-8"))
                export_timeline(job_id, {"timeline": tl, "options": {"format": "mp4"}})
                if procs[job_id].wait() != 0:
                    raise RuntimeError("Xuất lại video thất bại. Mở dự án để xem log và thử xuất lại.")
                status_of(job_id, d)
                cleanup_job(job_id)
            set_state({"state": "starting"})
            tiktok.upload(video, set_state)
        except Exception as e:  # noqa: BLE001
            msg = e.detail if isinstance(e, HTTPException) else str(e)
            set_state({"state": "error", "error": msg})

    set_state({"state": "starting"})
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True}


# ---------- các công cụ gộp chung (mỗi tab trên thanh tab là một app) ----------
TABS_JS = STATIC / "tabs.js"


@app.get("/tabs.js")
def tabs_js():
    return FileResponse(TABS_JS, media_type="application/javascript", headers={"Cache-Control": "no-store"})


@app.get("/settings.js")
def settings_js():
    """Cài đặt chung cho cả app (tabs.js tự nạp)."""
    return FileResponse(STATIC / "settings.js", media_type="application/javascript", headers={"Cache-Control": "no-store"})


@app.get("/studio.css")
def studio_css():
    """Bộ thiết kế chung cho mọi công cụ (tabs.js tự nạp)."""
    return FileResponse(STATIC / "studio.css", media_type="text/css", headers={"Cache-Control": "no-store"})


@app.get("/api/jobs/{job_id}/thumb")
def job_thumb(job_id: str):
    """Ảnh bìa dự án Music Video cho trang tổng quan: 1 khung hình của video đã xuất (lưu cache thumb.jpg)."""
    d = job_dir(job_id)
    vid, th = d / "video.mp4", d / "thumb.jpg"
    if not vid.is_file():
        raise HTTPException(404, "Chưa có video")
    if not th.is_file() or th.stat().st_mtime < vid.stat().st_mtime:
        import imageio_ffmpeg
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", "1", "-i", str(vid),
                        "-frames:v", "1", "-vf", "scale=480:-2", str(th)],
                       capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not th.is_file():
        raise HTTPException(404, "Không tạo được ảnh bìa")
    return FileResponse(th, media_type="image/jpeg")


# ---------- tab chính Bigspy AI Studio: tổng quan dự án gần đây của mọi công cụ ----------
RECENT_N = 8


def _mtime(*ps: Path) -> float:
    return max((p.stat().st_mtime for p in ps if p.exists()), default=0)


@app.get("/api/overview")
def overview():
    items, counts, running = [], {"mv": 0, "reup": 0, "voice": 0}, []
    # Music Video
    for m in list_jobs():
        d = job_dir(m["id"])
        it = {"tool": "mv", "id": m["id"], "name": m.get("title") or m["id"],
              "updated": _mtime(d / "job.json", d / "timeline.json", d / "video.mp4") or m.get("created", 0),
              "status": "running" if m["status"] in ("running", "queued") else "error" if m["status"] == "error"
              else "edits" if m.get("hasUnexportedEdits") else "done" if m.get("hasVideo") else "ready",
              "thumb": f"/api/jobs/{m['id']}/thumb" if m.get("hasVideo") else None,
              "open": f"/editor?id={m['id']}" if (d / "timeline.json").exists() else f"/music?job={m['id']}"}
        if m["status"] == "queued":
            it["stage"] = f"Đang chờ (thứ {m['queuePos']})"
        elif m.get("paused"):
            it["stage"] = "Tạm dừng – ưu tiên xuất video"
        items.append(it); counts["mv"] += 1
        if it["status"] == "running":
            running.append(it)
    # Reup Douyin
    try:
        from apps.reup.backend import pipeline as RP
        for f in RP.PROJECTS.glob("*/project.json"):
            try:
                p = RP.load(f.parent.name)
            except Exception:
                continue
            job = RP.JOBS.get(p["id"]) or {}
            st = "running" if job.get("running") else "error" if p.get("status") == "error" else \
                "done" if p.get("export") else "ready"
            it = {"tool": "reup", "id": p["id"], "name": p.get("name") or p["id"], "updated": f.stat().st_mtime,
                  "status": st, "stage": job.get("stage"), "thumb": f"/reup/files/{p['id']}/thumb.jpg",
                  "open": f"/reup/?p={p['id']}"}
            items.append(it); counts["reup"] += 1
            if st == "running":
                running.append(it)
    except Exception:
        pass
    # Voice Studio: mỗi lần đọc giọng là 1 mục trong Lịch sử
    try:
        from apps.voice.app.paths import data_dir as voice_dir
        hist = json.loads((voice_dir() / "history.json").read_text(encoding="utf-8"))
        hist = [h for h in hist if Path(h.get("file", "")).exists()]
        counts["voice"] = len(hist)
        for h in hist:
            txt = " ".join(str(h.get("text") or "").split())
            items.append({"tool": "voice", "id": h.get("rid") or h["file"], "name": txt[:80] or "Bản đọc",
                          "updated": float(h.get("created") or 0), "status": "done", "thumb": None,
                          "voice": h.get("voice"), "duration": float(h.get("duration") or 0), "open": "/voice/#history"})
    except Exception:
        pass
    items.sort(key=lambda x: x["updated"], reverse=True)
    return {"recent": items[:RECENT_N], "counts": counts, "running": running,
            "all": {"mv": "/music", "reup": "/reup/", "voice": "/voice/#history"}}


@app.get("/reup", include_in_schema=False)
def _reup_slash():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/reup/")


from apps.reup.backend.app import app as reup_app  # noqa: E402

app.mount("/reup", reup_app)


@app.get("/voice", include_in_schema=False)
def _voice_slash():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/voice/")


from apps.voice.web import app as voice_app  # noqa: E402

app.mount("/voice", voice_app)


@app.get("/files/{rest:path}", include_in_schema=False)
def _reup_old_files(rest: str):
    """Dự án Reup cũ lưu link dạng /files/... -> chuyển sang /reup/files/..."""
    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"/reup/files/{rest}")
