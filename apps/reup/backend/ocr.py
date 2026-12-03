"""Dò chữ cứng trên video (OCR) -> lớp che mờ + chữ Việt đã dịch nằm đè lên.

- Chữ trùng lời thoại (phụ đề cứng của video gốc): chỉ che mờ, vì phụ đề Việt của app đã hiện lời thoại.
- Chữ khác (tiêu đề, chú thích, bảng hiệu...): che mờ + chữ đã dịch đúng chỗ đó.
Mọi lớp che tạo ra mang "auto": "ocr" -> chạy lại sẽ thay thế, không đụng lớp che người dùng tự thêm.
"""
import re
import subprocess
from difflib import SequenceMatcher

import numpy as np

from .media import FFMPEG, NOWIN

FPS = 2.0                 # số khung hình đọc mỗi giây
MIN_SCORE = 0.6
_ocr = None


def _engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    return _ocr


def _foreign(text, src_lang):
    """Chữ cần dịch: có chữ Hán (zh) / có từ chữ cái (en, vi). Bỏ số, ký hiệu, chữ lẻ."""
    if src_lang == "zh":
        return bool(re.search(r"[㐀-鿿]", text))
    return bool(re.search(r"[^\W\d_]{2,}", text))


def _sim(a, b):
    return SequenceMatcher(None, a, b).ratio()


def _frames(video, W, H):
    """Đọc khung hình đã thu nhỏ (cạnh dài ~720) -> (giây, ảnh RGB, tỉ lệ)."""
    k = 720 / max(W, H)
    w, h = max(int(W * k) // 2 * 2, 2), max(int(H * k) // 2 * 2, 2)
    p = subprocess.Popen([FFMPEG, "-v", "error", "-i", str(video), "-vf", f"fps={FPS},scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, creationflags=NOWIN)
    n, size = 0, w * h * 3
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        yield n / FPS, np.frombuffer(buf, np.uint8).reshape(h, w, 3), w, h
        n += 1
    p.wait()


def _tracks(video, W, H, src_lang, duration, progress=None):
    """Gom các lần thấy cùng 1 dòng chữ ở cùng chỗ qua nhiều khung -> [{text, start, end, box}] (box tỉ lệ 0..1)."""
    ocr, active, done = _engine(), [], []
    total = max(int(duration * FPS), 1)
    for t, img, w, h in _frames(video, W, H):
        res, _ = ocr(img)
        dets = []
        for pts, text, score in res or []:
            text = text.strip()
            if float(score) < MIN_SCORE or not _foreign(text, src_lang):
                continue
            xs, ys = [p[0] / w for p in pts], [p[1] / h for p in pts]
            dets.append((text, [min(xs), min(ys), max(xs), max(ys)]))
        still = []
        for tr in active:
            if t - tr["last"] > 1.01 / FPS * 2:      # mất dấu quá 1 khung -> kết thúc
                done.append(tr)
            else:
                still.append(tr)
        active = still
        for text, b in dets:
            cy, hh = (b[1] + b[3]) / 2, b[3] - b[1]
            hit = next((tr for tr in active if tr["last"] < t
                        and abs((tr["box"][1] + tr["box"][3]) / 2 - cy) < max(hh, 0.02)
                        and _sim(tr["texts"][-1], text) >= 0.6), None)
            if hit:
                hit["last"] = t
                hit["texts"].append(text)
                hb = hit["box"]
                hit["box"] = [min(hb[0], b[0]), min(hb[1], b[1]), max(hb[2], b[2]), max(hb[3], b[3])]
            else:
                active.append({"first": t, "last": t, "texts": [text], "box": b})
        if progress:
            progress(min(t * FPS / total, 1.0))
    done += active
    out = []
    for tr in done:
        text = max(set(tr["texts"]), key=lambda s: (tr["texts"].count(s), len(s)))
        out.append({"text": text, "start": max(tr["first"] - 0.5 / FPS, 0),
                    "end": min(tr["last"] + 0.5 / FPS, duration), "box": tr["box"]})
    return sorted(out, key=lambda x: x["start"])


def _is_speech(tr, segments):
    """Dòng chữ là phụ đề cứng của lời thoại?"""
    for s in segments:
        if s["end"] < tr["start"] - 0.8 or s["start"] > tr["end"] + 0.8:
            continue
        src = re.sub(r"\W", "", s.get("src") or "")
        txt = re.sub(r"\W", "", tr["text"])
        if src and txt and (txt in src or _sim(src, txt) >= 0.45):
            return True
    return False


def _merge_subs(subs):
    """Phụ đề cứng: mỗi câu giữ khung sát chữ của nó (khung nhỏ = ít lộ vết mờ).
    Câu nối tiếp cùng hàng: kéo câu trước tới đầu câu sau -> không nhấp nháy giữa 2 câu."""
    out = []
    for tr in sorted(subs, key=lambda x: x["start"]):
        tr = {**tr, "box": list(tr["box"])}
        p = out[-1] if out else None
        if p and p["end"] < tr["start"] < p["end"] + 0.8 and not (tr["box"][3] < p["box"][1] or tr["box"][1] > p["box"][3]):
            p["end"] = tr["start"]
        out.append(tr)
    return out


def _pad(b, W, H):
    """Nới khung che: chữ OCR sát mép chữ, cần thêm viền để che hết nét và chừa chỗ viền mềm."""
    bh = b[3] - b[1]
    px, py = bh * 0.55 * H / W, bh * 0.55          # viền mềm ăn vào khoảng nới này, lõi vẫn phủ kín chữ
    x0, y0 = max(b[0] - px, 0), max(b[1] - py, 0)
    x1, y1 = min(b[2] + px, 1), min(b[3] + py, 1)
    return round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)


def fit_text(text, box_w, box_h, W, H, font="Arial"):
    """Chọn cỡ chữ (tỉ lệ theo H) + xuống dòng để chữ Việt vừa trong khung che."""
    from .pipeline import _text_w
    bw, bh = box_w * W * 0.92, box_h * H
    words = text.split()
    best = (0, text)
    for n in (1, 2, 3):
        if n > 1 and len(words) < n:
            break
        if n == 1:
            lines = [text]
        else:                                   # chia đều số chữ cho n dòng
            k = -(-len(words) // n)
            lines = [" ".join(words[i:i + k]) for i in range(0, len(words), k)]
        size = bh * 0.62 / (n * 1.15) if n > 1 else bh * 0.62
        widest = max(_text_w(ln, font, 100, True) for ln in lines) / 100
        size = min(size, bw / max(widest, 1e-6))
        if size > best[0] * 1.15:
            best = (size, "\n".join(lines))
    return round(max(best[0], 8) / H, 4), best[1]


def analyze(video, W, H, cfg, duration, segments=(), title="", progress=None, stage=None):
    """Dò + dịch chữ cứng trên 1 file video -> [{start, end, x, y, w, h, orig, text?, fs?}] (thời gian & toạ độ theo file,
    toạ độ là góc trên-trái + rộng/cao, tỉ lệ 0..1). Dùng chung cho Reup Douyin và Studio."""
    from . import translate
    stage and stage("Đang dò chữ trên video (lần đầu sẽ tải model)")
    tracks = _tracks(video, W, H, cfg["src"], duration, progress)
    # dải phụ đề cứng: cùng 1 hàng mà có >= 3 câu khác nhau lần lượt hiện -> cả hàng là phụ đề lời thoại
    cy = lambda t: (t["box"][1] + t["box"][3]) / 2
    band = lambda t: [u for u in tracks if abs(cy(u) - cy(t)) < 0.03]
    in_band = lambda t: len({u["text"] for u in band(t)}) >= 3
    subs = [t for t in tracks if _is_speech(t, segments) or in_band(t)]
    others = [t for t in tracks if t not in subs]
    # chữ không phải lời thoại cùng chỗ, nối tiếp -> gộp (cùng tiêu đề bị OCR tách đoạn)
    merged = []
    for t in others:
        p = next((m for m in merged if _sim(m["text"], t["text"]) >= 0.7 and t["start"] - m["end"] < 1.5
                  and abs(m["box"][1] - t["box"][1]) < 0.03), None)
        if p:
            p["end"] = max(p["end"], t["end"])
            p["box"] = [min(p["box"][0], t["box"][0]), min(p["box"][1], t["box"][1]),
                        max(p["box"][2], t["box"][2]), max(p["box"][3], t["box"][3])]
        else:
            merged.append({**t, "box": list(t["box"])})
    others = [t for t in merged if t["end"] - t["start"] >= 0.9]
    if others:
        stage and stage("Đang dịch chữ trên video bằng Claude")
        translate.translate_onscreen(others, list(segments), cfg, title)
    out = []
    for t in _merge_subs(subs) + others:
        x, y, w, h = _pad(t["box"], W, H)
        it = {"start": round(t["start"], 2), "end": round(t["end"], 2), "x": x, "y": y, "w": w, "h": h, "orig": t["text"]}
        vi = (t.get("dst") or "").strip()
        if t in others and vi:
            tb = t["box"]                       # chữ dịch cỡ ~ chữ gốc, không phình theo khung che
            fs, vi = fit_text(vi, min(tb[2] - tb[0] + (tb[3] - tb[1]) * H / W, 1), (tb[3] - tb[1]) * 1.6, W, H)
            it.update(text=vi, fs=fs)
        out.append(it)
    return out, len(subs), len(others)


def detect(pid, progress=None, stage=None):
    from . import pipeline as P
    from .config import MODES
    proj, d = P.load(pid), P.pdir(pid)
    cfg = MODES[proj["mode"]]
    W, H = proj["video"]["width"], proj["video"]["height"]
    items, n_sub, n_txt = analyze(d / proj["source"], W, H, cfg, proj["video"]["duration"], proj["segments"],
                                  proj.get("name", ""), progress, stage)
    proj = P.load(pid)                          # người dùng có thể đã sửa trong lúc chạy
    proj["covers"] = [c for c in proj["covers"] if c.get("auto") != "ocr"]
    import time
    nid = int(time.time() * 1000)
    for it in items:
        c = {"id": nid, "auto": "ocr", "row": "covers", "start": it["start"], "end": it["end"],
             "x": it["x"], "y": it["y"], "w": it["w"], "h": it["h"], "orig": it["orig"],
             # mờ vừa đủ xóa nét chữ (theo cỡ chữ), gần như không tối, viền tan rộng -> hòa vào cảnh
             "mode": "erase", "blur": 0.02, "darken": 0.1, "feather": 0.4}   # xoá chữ, vẽ lại nền; đổi sang làm mờ được
        if it.get("text"):
            c.update(text=it["text"], fs=it["fs"], tcolor="#ffffff")
        proj["covers"].append(c)
        nid += 1
    P.save(pid, proj)
    stage and stage("Đang xoá chữ cho bản xem trước")
    P.update_clean_preview(pid)
    return n_sub, n_txt
