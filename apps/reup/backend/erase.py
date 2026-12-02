"""Xoá chữ cứng khỏi video: trong khung lớp che kiểu "erase", tìm nét chữ rồi vẽ lại nền từ vùng xung quanh
(OpenCV inpaint) -> tự nhiên hơn hẳn làm mờ, không để lại vệt trắng của chữ."""
import hashlib
import json
import subprocess

import numpy as np

from .media import FFMPEG, NOWIN


def erase_covers(covers):
    return [c for c in covers if c.get("mode") == "erase"]


def _key(covers, src):
    keep = [{k: c.get(k) for k in ("start", "end", "x", "y", "w", "h")} for c in erase_covers(covers)]
    return hashlib.md5((json.dumps(keep, sort_keys=True) + str(src)).encode()).hexdigest()[:12]


def _erase_frame(img, boxes):
    import cv2
    H, W = img.shape[:2]
    for x, y, w, h in boxes:
        x0, y0 = max(int(x * W), 0), max(int(y * H), 0)
        x1, y1 = min(int((x + w) * W), W), min(int((y + h) * H), H)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        roi = img[y0:y1, x0:x1]
        g = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        k = max((y1 - y0) // 2 * 2 + 1, 3)
        bg = cv2.medianBlur(g, min(k, 255))
        m = (cv2.absdiff(g, bg) > 35).astype(np.uint8) * 255      # nét chữ + viền chữ khác hẳn nền
        d = max(int((y1 - y0) * 0.06), 2)
        m = cv2.dilate(m, np.ones((d, d), np.uint8), iterations=2)
        if m.any():
            roi[:] = cv2.inpaint(roi, m, max(d * 2, 3), cv2.INPAINT_TELEA)
    return img


def erase_video(src, dst, covers, fps, crf=18, preset="veryfast", progress=None, duration=0):
    """Ghi dst = src (chỉ hình) đã xoá chữ trong các lớp che "erase". Âm thanh lấy từ file gốc khi xuất."""
    from .media import probe
    info = probe(src)
    W, H = info["width"], info["height"]
    ers = erase_covers(covers)
    rd = subprocess.Popen([FFMPEG, "-v", "error", "-i", str(src), "-f", "rawvideo", "-pix_fmt", "bgr24", "-r", str(fps), "-"],
                          stdout=subprocess.PIPE, creationflags=NOWIN)
    wr = subprocess.Popen([FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                           "-r", str(fps), "-i", "-", "-i", str(src), "-map", "0:v", "-map", "1:a?", "-c:a", "copy",
                           "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
                           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
                          stdin=subprocess.PIPE, creationflags=NOWIN)
    size, n = W * H * 3, 0
    try:
        while True:
            buf = rd.stdout.read(size)
            if len(buf) < size:
                break
            t = n / fps
            boxes = [(c["x"], c["y"], c["w"], c["h"]) for c in ers if c["start"] <= t <= c["end"]]
            img = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
            if boxes:
                img = _erase_frame(img.copy(), boxes)
            wr.stdin.write(img.tobytes())
            n += 1
            if progress and duration and n % 15 == 0:
                progress(min(t / duration, 1.0))
    finally:
        wr.stdin.close()
        wr.wait()
        rd.wait()
    if wr.returncode != 0:
        raise RuntimeError("Xoá chữ trên video lỗi (FFmpeg)")


def cached(d, name, src, covers, fps, **kw):
    """Tạo (hoặc dùng lại nếu lớp che không đổi) bản đã xoá chữ. Trả tên file, hoặc None nếu không có lớp xoá chữ."""
    if not erase_covers(covers):
        return None
    out = f"{name}_{_key(covers, src)}.mp4"
    if not (d / out).exists():
        for old in d.glob(f"{name}_*.mp4"):
            old.unlink(missing_ok=True)
        erase_video(d / src, d / (out + ".tmp.mp4"), covers, fps, **kw)
        (d / (out + ".tmp.mp4")).replace(d / out)
    return out
