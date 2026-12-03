"""Công cụ video của Studio chạy bằng FFmpeg / OpenCV (dùng chung bộ máy của Reup Douyin):
xoá chữ (vẽ lại nền), dò + dịch chữ trên video, quay ngược / lật, chụp khung hình để đóng băng."""
import hashlib
import json
import secrets
import threading
from pathlib import Path

from apps.reup.backend import erase, media as RM

ONSCREEN: dict[str, dict] = {}   # job_id -> trạng thái dò chữ đang chạy


def _probe(f: Path):
    return RM.probe(f)


def _rect(c: dict, vw: int, vh: int, W: int, H: int):
    """Khung hiển thị của clip video trên khung hình (px): tâm, rộng, cao (theo kiểu khớp + phóng)."""
    a = vw / max(vh, 1)
    contain = (c.get("fit") or "cover") == "contain"
    if (a > W / H) == contain:
        dw, dh = W, W / a
    else:
        dw, dh = H * a, H
    s = float(c.get("scale") or 1)
    return (float(c.get("x", 50)) / 100 * W, float(c.get("y", 50)) / 100 * H, dw * s, dh * s)


def _main_videos(tl: dict):
    main = {t["id"] for t in tl["tracks"] if t.get("kind") == "main"}
    return [c for c in tl["clips"] if c.get("type") == "video" and c.get("track") in main]


def apply_erase(public: Path, job_id: str, tl: dict) -> int:
    """Mọi lớp che kiểu "Xoá chữ" -> vẽ lại nền thẳng trên file video của các clip Video chính bên dưới
    (file mới, có lưu đệm). Clip không còn lớp xoá chữ -> trả về file gốc. Trả số clip đã xử lý."""
    W, H = tl["width"], tl["height"]
    covers = [c for c in tl["clips"] if c.get("type") == "cover" and c.get("mode") == "erase"]
    n = 0
    for v in _main_videos(tl):
        base = (v.get("eraseOf") or {}).get("src") or v["src"]
        f = public / base
        if not f.is_file():
            continue
        sp = float(v.get("speed") or 1)
        a0, a1 = v["start"], v["start"] + v["dur"]
        mine = [c for c in covers if c["start"] < a1 and c["start"] + c["dur"] > a0]
        if not mine:
            if v.get("eraseOf"):
                v["src"] = base
                v.pop("eraseOf", None)
            continue
        info = _probe(f)
        vw, vh = info["width"], info["height"]
        cx, cy, dw, dh = _rect(v, vw, vh, W, H)
        boxes = []
        for c in mine:
            x0 = (c["x"] - c["w"] / 2) / 100 * W - (cx - dw / 2)
            y0 = (c["y"] - c["h"] / 2) / 100 * H - (cy - dh / 2)
            fx0, fy0 = max(x0 / dw, 0), max(y0 / dh, 0)
            fx1, fy1 = min((x0 + c["w"] / 100 * W) / dw, 1), min((y0 + c["h"] / 100 * H) / dh, 1)
            if fx1 - fx0 < 0.005 or fy1 - fy0 < 0.005:
                continue
            s = float(v.get("in") or 0) + (max(c["start"], a0) - a0) * sp
            e = float(v.get("in") or 0) + (min(c["start"] + c["dur"], a1) - a0) * sp
            boxes.append({"mode": "erase", "start": round(s, 3), "end": round(e, 3),
                          "x": round(fx0, 4), "y": round(fy0, 4), "w": round(fx1 - fx0, 4), "h": round(fy1 - fy0, 4)})
        if not boxes:
            continue
        key = hashlib.md5((base + json.dumps(boxes, sort_keys=True)).encode()).hexdigest()[:12]
        rel = f"jobs/{job_id}/media/erase-{key}.mp4"
        out = public / rel
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp.mp4")
            erase.erase_video(f, tmp, boxes, info.get("fps") or 30, crf=16, duration=info["duration"])
            tmp.replace(out)
        v["eraseOf"] = {"src": base}
        v["src"] = rel
        n += 1
    return n


def onscreen_start(public: Path, job_id: str, tl: dict, clip_id: str, mode: str):
    """Chạy nền: dò + dịch chữ trên clip video -> các khung xoá chữ + khối chữ dịch (thời gian & toạ độ timeline)."""
    from apps.reup.backend import ocr
    from apps.reup.backend.config import MODES
    v = next((c for c in tl["clips"] if c.get("id") == clip_id and c.get("type") == "video"), None)
    if not v:
        raise ValueError("Chọn một clip video trước")
    if (ONSCREEN.get(job_id) or {}).get("running"):
        raise ValueError("Đang dò chữ – chờ xong")
    st = ONSCREEN[job_id] = {"running": True, "stage": "Bắt đầu", "progress": 0, "error": None, "items": None, "clip": clip_id}
    W, H = tl["width"], tl["height"]

    def run():
        try:
            f = public / ((v.get("eraseOf") or {}).get("src") or v["src"])
            info = _probe(f)
            vw, vh = info["width"], info["height"]
            cfg = MODES.get(mode) or MODES["zh-vi"]
            items, ns, nt = ocr.analyze(f, vw, vh, cfg, info["duration"], [], tl.get("reup", {}).get("title", ""),
                                        lambda p: st.update(progress=round(p, 3)), lambda m: st.update(stage=m, progress=0))
            cx, cy, dw, dh = _rect(v, vw, vh, W, H)
            sp, vin, a0, a1 = float(v.get("speed") or 1), float(v.get("in") or 0), v["start"], v["start"] + v["dur"]
            out = []
            for it in items:
                s = max(a0 + (it["start"] - vin) / sp, a0)
                e = min(a0 + (it["end"] - vin) / sp, a1)
                if e - s < 0.1:
                    continue
                px, py = cx - dw / 2 + it["x"] * dw, cy - dh / 2 + it["y"] * dh
                pw, ph = it["w"] * dw, it["h"] * dh
                out.append({"start": round(s, 3), "dur": round(e - s, 3), "x": round((px + pw / 2) / W * 100, 2),
                            "y": round((py + ph / 2) / H * 100, 2), "w": round(pw / W * 100, 2), "h": round(ph / H * 100, 2),
                            "orig": it["orig"], "text": it.get("text"), "fs": round(it.get("fs", 0) * dh) if it.get("text") else None})
            st.update(running=False, items=out, stage=f"Xong: xoá {ns} dòng phụ đề cứng, dịch {nt} dòng chữ", progress=1)
        except Exception as e:  # noqa: BLE001
            st.update(running=False, error=str(e), stage="Lỗi")
    threading.Thread(target=run, daemon=True).start()


def clip_fx(public: Path, job_id: str, src: str, a: float, span: float, fx: str) -> dict:
    """Quay ngược / lật ngang / lật dọc 1 đoạn [a, a+span] của file -> file mới (đoạn đúng bằng span)."""
    f = public / src
    if not f.is_file():
        raise ValueError("Không thấy file nguồn")
    vf = {"reverse": "reverse", "hflip": "hflip", "vflip": "vflip"}[fx]
    rel = f"jobs/{job_id}/media/{fx}-{secrets.token_hex(3)}.mp4"
    out = public / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    has_a = _probe(f).get("has_audio")
    args = ["-ss", f"{a:.3f}", "-t", f"{span:.3f}", "-i", str(f), "-vf", f"setpts=PTS-STARTPTS,{vf},format=yuv420p"]
    args += (["-af", "asetpts=PTS-STARTPTS" + (",areverse" if fx == "reverse" else "")] if has_a else ["-an"])
    RM.run([*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", *(["-c:a", "aac", "-b:a", "192k"] if has_a else []),
            "-movflags", "+faststart", str(out)])
    return {"src": rel, "duration": round(_probe(out)["duration"] or span, 3), "type": "video"}


def frame(public: Path, job_id: str, src: str, t: float) -> dict:
    """Chụp 1 khung hình tại giây t của file -> ảnh PNG (để đóng băng)."""
    f = public / src
    if not f.is_file():
        raise ValueError("Không thấy file nguồn")
    rel = f"jobs/{job_id}/media/freeze-{secrets.token_hex(3)}.png"
    out = public / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    RM.run(["-ss", f"{max(t, 0):.3f}", "-i", str(f), "-frames:v", "1", str(out)])
    return {"src": rel, "type": "image"}
