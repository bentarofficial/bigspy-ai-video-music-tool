"""Isolated Karaoke jobs for the local Studio. Existing tabs retain their routes."""
import json
import math
import os
import re
import secrets
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from musicvideo import karaoke
from musicvideo.config import OUTPUT_DIR, load_env

router = APIRouter()
STATIC = Path(__file__).parent / "static"
JOBS = OUTPUT_DIR / "karaoke"
MAX_UPLOAD = 120 * 1024 * 1024
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"}
WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="karaoke")
SLOT = threading.BoundedSemaphore(1)
ACTIVE = set()
STATE_LOCK = threading.RLock()


def store(d, status, message):
    with STATE_LOCK:
        path = d / "state.json"
        tmp = d / "state.tmp"
        tmp.write_text(json.dumps({"status": status, "message": message}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)


def run_job(d, meta):
    try:
        karaoke.run(d, meta, lambda msg: store(d, "running", msg))
        store(d, "done", "Video đã xuất. Xem và duyệt trước khi đăng.")
    except (ValueError, RuntimeError) as exc:
        store(d, "error", str(exc)[:400])
    except Exception:
        store(d, "error", "Không thể dựng video. Kiểm tra FFmpeg, mạng, dung lượng và bản nhạc rồi thử lại.")
    finally:
        with STATE_LOCK:
            ACTIVE.discard(d.name)
        SLOT.release()


@router.get("/karaoke")
def page():
    return FileResponse(STATIC / "karaoke.html")


@router.get("/karaoke.js")
def js():
    return FileResponse(STATIC / "karaoke.js", media_type="application/javascript")


@router.get("/api/karaoke/config")
def config():
    load_env()
    return {"pexelsConfigured": bool(os.environ.get("PEXELS_API_KEY", "").strip())}


async def receive(upload, d, label):
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in AUDIO_EXT:
        raise HTTPException(400, "Chỉ nhận MP3, WAV, M4A, FLAC, OGG hoặc AAC.")
    target = d / (label + ext)
    n = 0
    with target.open("wb") as f:
        while piece := await upload.read(1024 * 1024):
            n += len(piece)
            if n > MAX_UPLOAD:
                raise HTTPException(413, "Mỗi file âm thanh tối đa 120 MB.")
            f.write(piece)
    if not n:
        raise HTTPException(400, "File âm thanh rỗng.")
    return target.name


def job_dir(ident):
    if not re.fullmatch(r"[a-f0-9]{24}", ident) or not (d := JOBS / ident).is_dir():
        raise HTTPException(404, "Không tìm thấy video karaoke.")
    return d


@router.post("/api/karaoke/jobs", status_code=202)
async def submit(guide: UploadFile = File(...), backing: UploadFile = File(...),
                 lyrics: str = Form(...), title: str = Form(...),
                 background: str = Form("pexels"), theme: str = Form(""),
                 offset: str = Form(""), model: str = Form("small")):
    title, lyrics = title.strip(), lyrics.strip()
    if not 1 <= len(title) <= 120 or not 1 <= len(lyrics) <= 18000:
        raise HTTPException(400, "Cần tên bài (tối đa 120 ký tự) và lời bài hát (tối đa 18.000 ký tự).")
    if background not in {"pexels", "solid"} or model not in {"base", "small", "medium"}:
        raise HTTPException(400, "Nền hoặc model nhận diện không hợp lệ.")
    if background == "pexels" and not config()["pexelsConfigured"]:
        raise HTTPException(400, "Chưa có PEXELS_API_KEY. Thêm trong .env hoặc chọn nền tĩnh.")
    try:
        shift = float(offset) if offset.strip() else None
        if shift is not None and (not math.isfinite(shift) or abs(shift) > karaoke.MAX_OFFSET):
            raise ValueError()
    except ValueError as exc:
        raise HTTPException(400, "Độ lệch phải từ -6 đến +6 giây.") from exc
    if not SLOT.acquire(blocking=False):
        raise HTTPException(409, "Đang dựng một video karaoke. Đợi video đó hoàn thành rồi thử lại.")
    d = JOBS / secrets.token_hex(12)
    try:
        d.mkdir(parents=True, exist_ok=False)
        meta = {"title": title, "guide": await receive(guide, d, "guide"),
                "backing": await receive(backing, d, "backing"), "background": background,
                "theme": theme[:95], "offset": shift, "model": model}
        (d / "lyrics.txt").write_text(lyrics, encoding="utf-8")
        (d / "meta.json").write_text(json.dumps({"title": title}, ensure_ascii=False), encoding="utf-8")
        store(d, "running", "Đang chuẩn bị dựng…")
        with STATE_LOCK:
            ACTIVE.add(d.name)
        WORKER.submit(run_job, d, meta)
    except BaseException:
        with STATE_LOCK:
            ACTIVE.discard(d.name)
        shutil.rmtree(d, ignore_errors=True)
        SLOT.release()
        raise
    return {"id": d.name}


@router.get("/api/karaoke/jobs/{ident}")
def status(ident):
    d = job_dir(ident)
    with STATE_LOCK:
        if not (d / "state.json").is_file():
            raise HTTPException(404, "Video chưa được chuẩn bị.")
        s = json.loads((d / "state.json").read_text(encoding="utf-8"))
        if s["status"] == "running" and ident not in ACTIVE:
            s = {"status": "error", "message": "Ứng dụng đã dừng giữa lúc dựng. Hãy gửi lại để dựng."}
    if s["status"] == "done":
        s["video"] = f"/api/karaoke/jobs/{ident}/video"
        s["credits"] = f"/api/karaoke/jobs/{ident}/credits"
    return s


@router.get("/api/karaoke/jobs/{ident}/video")
def video(ident, download: bool = False):
    d = job_dir(ident)
    f = d / "karaoke.mp4"
    if not f.is_file():
        raise HTTPException(404, "Chưa có video.")
    title = json.loads((d / "meta.json").read_text(encoding="utf-8"))["title"]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .") or "Karaoke"
    return FileResponse(f, media_type="video/mp4", filename=f"{name} - Karaoke.mp4" if download else None)


@router.get("/api/karaoke/jobs/{ident}/credits")
def credits(ident):
    d = job_dir(ident)
    f = d / "sources.json"
    if not f.is_file() or not (d / "karaoke.mp4").is_file():
        raise HTTPException(404, "Chưa có danh sách nguồn.")
    return FileResponse(f, media_type="application/json", filename="nguon-pexels.json")
