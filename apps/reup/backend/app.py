import os
import shutil
import threading

from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import hashlib

from . import media, tts, voices
from . import pipeline as P
from .config import FRONTEND, MODES, PROJECTS, VOICES

app = FastAPI(title="Reup Douyin")
SAMPLES = PROJECTS / "_samples"


@app.on_event("startup")
def _warmup():
    # Nạp VieNeu + danh sách giọng ngay khi bật app (mất ~20s, chạy nền)
    threading.Thread(target=voices.load, daemon=True).start()


@app.get("/api/voice_sample")
def voice_sample(voice: str):
    """Đọc thử 1 câu mẫu với giọng đã chọn (lưu đệm)."""
    SAMPLES.mkdir(exist_ok=True)
    key = hashlib.md5(voice.encode()).hexdigest()[:10]
    out = SAMPLES / f"{key}.wav"
    if not out.exists():
        src = SAMPLES / f"{key}_src.{tts.EXT.get(voice.partition(':')[0], 'mp3')}"
        try:
            en = any(v["id"] == voice and v.get("lang") == "en" for v in VOICES)
            text = ("Hi there! This is a quick voice preview for your video. How does it sound?" if en
                    else "Xin chào, đây là giọng đọc thử cho video của bạn. Nghe có hay không nào?")
            tts.synth(text, voice, src)
            media.to_wav(src, out)
        except Exception as e:
            raise HTTPException(500, f"Đọc thử lỗi: {e}")
    return {"url": f"/reup/files/_samples/{out.name}"}


@app.middleware("http")
async def no_cache_ui(request, call_next):
    resp = await call_next(request)
    if "/files/" not in request.url.path:
        resp.headers["Cache-Control"] = "no-store"
    return resp


def _check(pid):
    if not (PROJECTS / pid / "project.json").exists():
        raise HTTPException(404, "Không có dự án")


@app.get("/api/voices")
def list_voices():
    return {"voices": VOICES, "loading": not VOICES}


@app.get("/api/projects")
def list_projects():
    out = []
    for f in sorted(PROJECTS.glob("*/project.json"), key=lambda f: -f.stat().st_mtime):
        p = P.load(f.parent.name)
        out.append({"id": p["id"], "name": p["name"], "status": p["status"],
                    "video": p["video"], "blank": p.get("blank", False), "job": P.JOBS.get(p["id"])})
    return out


@app.get("/api/modes")
def list_modes():
    return [{"id": k, **v} for k, v in MODES.items()]


@app.post("/api/projects")
async def upload(file: UploadFile = File(...), mode: str = Form("zh-vi")):
    data = await file.read()
    return P.create_project(file.filename or "video.mp4", data, mode)


@app.post("/api/projects/blank")
def create_blank(body: dict = Body(...)):
    w, h = int(body.get("width", 1080)), int(body.get("height", 1920))
    if not (240 <= w <= 4096 and 240 <= h <= 4096):
        raise HTTPException(400, "Kích thước khung không hợp lệ")
    return P.create_blank(body.get("name", ""), w, h, body.get("mode", "zh-vi"))


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    _check(pid)
    return {**P.load(pid), "job": P.JOBS.get(pid)}


@app.put("/api/projects/{pid}")
def put_project(pid: str, proj: dict = Body(...)):
    _check(pid)
    proj.pop("job", None)
    cur = P.load(pid)
    if proj.get("source") and proj["source"] != cur["source"]:
        raise HTTPException(409, "Dự án đã đổi video gốc – hãy tải lại")
    for k in ("settings", "style", "speakers", "segments", "covers", "name", "clips", "overlays", "sfx", "hide_subs", "trackState", "canvas", "tracks", "texts"):
        if k in proj:
            cur[k] = proj[k]
    P.save(pid, cur)
    return {"ok": True}


@app.post("/api/projects/{pid}/tts/{seg_id}")
def regen_tts(pid: str, seg_id: int, variant: int = 0):
    _check(pid)
    proj = P.load(pid)
    seg = next((s for s in proj["segments"] if s["id"] == seg_id), None)
    if not seg:
        raise HTTPException(404, "Không có câu")
    try:
        P.synth_segment(pid, proj, seg, variant)
        seg.pop("tts_error", None)
    except Exception as e:
        raise HTTPException(500, f"Đọc giọng lỗi: {e}")
    P.save(pid, proj)
    return seg


@app.post("/api/projects/{pid}/export")
def export(pid: str, body: dict = Body(default={})):
    _check(pid)
    if (P.JOBS.get(pid) or {}).get("running"):
        raise HTTPException(409, "Đang có tác vụ chạy")
    threading.Thread(target=P.export, args=(pid, body), daemon=True).start()
    return {"ok": True}


@app.post("/api/projects/{pid}/open-export")
def open_export(pid: str):
    """Mở Explorer, chọn sẵn file vừa xuất."""
    import subprocess
    _check(pid)
    f = P.load(pid).get("export_path")
    if not f or not os.path.exists(f):
        raise HTTPException(404, "Chưa có file xuất")
    subprocess.Popen(["explorer", "/select,", f])
    return {"ok": True}


MEDIA_KIND = {".mp4": "video", ".mov": "video", ".webm": "video", ".mkv": "video", ".m4v": "video",
              ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".aac": "audio", ".ogg": "audio",
              ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image", ".webp": "image"}


@app.get("/api/projects/{pid}/media")
def list_media(pid: str):
    """Các file của dự án: video gốc, video đã xuất, file người dùng nhập vào media/."""
    _check(pid)
    import json
    proj, d = P.load(pid), PROJECTS / pid
    used = {c["path"] for c in proj["clips"]} | {o["path"] for o in proj["overlays"]} | {s["path"] for s in proj["sfx"]}
    v = proj["video"]
    out = [{"name": f"{proj['name']} (gốc)", "path": proj["source"], "kind": "video", "source": True,
            "duration": v["duration"], "width": v["width"], "height": v["height"], "has_audio": v["has_audio"],
            "thumb": f"/reup/files/{pid}/thumb.jpg", "preview": f"/reup/files/{pid}/preview.mp4"}]
    if proj.get("blank"):          # dự án trống: video đen giữ chỗ không hiện ra
        out = []
    mdir = d / "media"
    for f in sorted(mdir.glob("*")) if mdir.exists() else []:
        kind = MEDIA_KIND.get(f.suffix.lower())
        if not kind or f.name.endswith((".thumb.jpg", ".preview.mp4")):
            continue
        item = {"name": f.name, "path": f"media/{f.name}", "kind": kind, "preview": f"/reup/files/{pid}/media/{f.name}"}
        meta = mdir / f"{f.name}.json"
        if meta.exists():
            item.update(json.loads(meta.read_text(encoding="utf-8")))
        if kind == "image":
            item["thumb"] = f"/reup/files/{pid}/media/{f.name}"
        out.append(item)
    for item in out:
        item["used"] = item["path"] in used
    return out


@app.delete("/api/projects/{pid}/media")
def delete_media(pid: str, path: str):
    from pathlib import Path
    _check(pid)
    name = Path(path).name
    if not path.startswith("media/") or name != path[6:]:
        raise HTTPException(400, "Chỉ xóa được file đã nhập")
    proj = P.load(pid)
    if any(x["path"] == path for x in proj["clips"] + proj["overlays"] + proj["sfx"]):
        raise HTTPException(409, "File đang dùng trên timeline – xóa khỏi timeline trước")
    mdir = PROJECTS / pid / "media"
    for f in (mdir / name, mdir / f"{name}.json", mdir / f"{name}.thumb.jpg", mdir / f"{name}.preview.mp4"):
        f.unlink(missing_ok=True)
    return {"ok": True}


@app.post("/api/projects/{pid}/media")
async def import_media(pid: str, file: UploadFile = File(...)):
    import json
    from pathlib import Path
    _check(pid)
    name = Path(file.filename or "file").name
    kind = MEDIA_KIND.get(Path(name).suffix.lower())
    if not kind:
        raise HTTPException(400, "Định dạng chưa hỗ trợ")
    mdir = PROJECTS / pid / "media"
    mdir.mkdir(exist_ok=True)
    dst = mdir / name
    dst.write_bytes(await file.read())
    meta = {}
    if kind in ("video", "audio"):
        info = media.probe(dst)
        meta["duration"] = info["duration"]
        if kind == "video":
            meta.update(width=info["width"], height=info["height"], has_audio=info["has_audio"])
            try:
                media.thumbnail(dst, mdir / f"{name}.thumb.jpg", ss=min(1.0, info["duration"] / 2))
                meta["thumb"] = f"/reup/files/{pid}/media/{name}.thumb.jpg"
            except Exception:
                pass
            try:  # bản xem trước H.264 để trình duyệt phát chắc chắn được
                media.preview_proxy(dst, mdir / f"{name}.preview.mp4")
                meta["preview"] = f"/reup/files/{pid}/media/{name}.preview.mp4"
            except Exception:
                pass
    elif kind == "image":
        from PIL import Image
        with Image.open(dst) as im:
            meta.update(width=im.width, height=im.height)
    (mdir / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
    return {"ok": True}


@app.post("/api/projects/{pid}/reprocess")
def reprocess(pid: str):
    _check(pid)
    if (P.JOBS.get(pid) or {}).get("running"):
        raise HTTPException(409, "Đang có tác vụ chạy")
    proj = P.load(pid)
    if proj.get("blank"):
        raise HTTPException(400, "Dự án trống không có video gốc để xử lý")
    proj["status"] = "processing"
    P.save(pid, proj)
    threading.Thread(target=P.process, args=(pid,), daemon=True).start()
    return {"ok": True}


@app.post("/api/projects/{pid}/extract_subs")
def extract_subs(pid: str):
    """Dự án trống: ghép timeline thành video gốc rồi tự nhận dạng + dịch + đọc giọng."""
    _check(pid)
    if (P.JOBS.get(pid) or {}).get("running"):
        raise HTTPException(409, "Đang có tác vụ chạy")
    if not P.load(pid).get("blank"):
        raise HTTPException(400, "Chỉ dùng cho dự án trống")
    threading.Thread(target=P.flatten_timeline, args=(pid,), daemon=True).start()
    return {"ok": True}


@app.post("/api/projects/{pid}/onscreen_text")
def onscreen_text(pid: str):
    """Dò chữ cứng trên video gốc -> lớp che mờ + chữ đã dịch (thay các lớp che tự động lần trước)."""
    _check(pid)
    if (P.JOBS.get(pid) or {}).get("running"):
        raise HTTPException(409, "Đang có tác vụ chạy")
    if P.load(pid).get("blank"):
        raise HTTPException(400, "Dự án trống chưa có video gốc – hãy Trích xuất phụ đề trước")

    def run():
        from . import ocr
        P.set_job(pid, "Đang dò chữ trên video", running=True, error="")
        try:
            n_sub, n_txt = ocr.detect(pid, lambda p: P.set_job(pid, progress=p), lambda m: P.set_job(pid, m))
            P.set_job(pid, f"Xong: che {n_sub} phụ đề cứng, dịch {n_txt} dòng chữ", running=False)
        except Exception as e:
            P.set_job(pid, "Lỗi", running=False, error=f"Dò chữ trên video lỗi: {e}")
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True}


@app.post("/api/projects/{pid}/clean_preview")
def clean_preview(pid: str):
    """Làm lại bản xem trước đã xoá chữ (sau khi sửa / thêm lớp che kiểu Xoá chữ)."""
    _check(pid)
    if (P.JOBS.get(pid) or {}).get("running"):
        raise HTTPException(409, "Đang có tác vụ chạy")

    def run():
        P.set_job(pid, "Đang xoá chữ cho bản xem trước", running=True, error="")
        try:
            P.update_clean_preview(pid)
            P.set_job(pid, "Đã cập nhật bản xem trước", running=False)
        except Exception as e:
            P.set_job(pid, "Lỗi", running=False, error=f"Xoá chữ lỗi: {e}")
    threading.Thread(target=run, daemon=True).start()
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def delete(pid: str):
    _check(pid)
    shutil.rmtree(PROJECTS / pid, ignore_errors=True)
    return {"ok": True}


app.mount("/files", StaticFiles(directory=PROJECTS), name="files")
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="ui")
