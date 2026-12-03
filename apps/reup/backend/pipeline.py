"""Quy trình tự động: video -> nhận dạng -> người nói -> dịch -> giọng đọc. Và xuất video.

Mô hình dữ liệu dự án:
- segments / covers: gắn theo THỜI GIAN VIDEO GỐC (start/end tính bằng giây của file gốc)
  -> tách, xóa, chèn đoạn trên track chính không bao giờ làm lệch phụ đề / giọng đọc.
- clips: track video chính, phát lần lượt (nam châm, không có khoảng trống).
    {"id", "kind": "source"|"media", "path", "media": "video"|"image", "in", "out", "volume"}
- overlays: ảnh / sticker trên các track hình phía trên, theo THỜI GIAN TIMELINE.
- sfx: âm thanh hiệu ứng / nhạc trên các track âm thanh phía dưới, theo THỜI GIAN TIMELINE.
"""
import hashlib
import re
import json
import threading
import traceback
import uuid
import wave
from pathlib import Path

import numpy as np

from . import asr, media, translate, tts
from .config import DEFAULT_MODE, MAX_TEMPO, MODES, PROJECTS, SPEAKER_COLORS, VOICES
from .voices import default_for

JOBS = {}  # project_id -> {"stage", "progress", "error", "running"}
_lock = threading.Lock()


# ---------------- lưu / đọc dự án ----------------
def pdir(pid):
    return PROJECTS / pid


def migrate(proj):
    """Nâng cấp dự án cũ (zh/vi, chưa có track) lên cấu trúc mới."""
    proj.setdefault("mode", DEFAULT_MODE)
    for s in proj.get("segments", []):
        if "zh" in s:
            s["src"] = s.pop("zh")
        if "vi" in s:
            s["dst"] = s.pop("vi")
    if not proj.get("clips") and not proj.get("blank"):
        proj["clips"] = [{"id": 1, "kind": "source", "path": proj["source"], "media": "video",
                          "in": 0, "out": proj["video"]["duration"], "volume": 1}]
    proj.setdefault("overlays", [])
    proj.setdefault("sfx", [])
    proj.setdefault("covers", [])
    proj.setdefault("texts", [])
    # khung hình xuất (canvas): mặc định = khung video gốc, video gốc lấp khung bằng nền mờ
    proj.setdefault("canvas", {"w": proj["video"]["width"], "h": proj["video"]["height"],
                               "fit": "blur", "zoom": 1, "ox": 0, "oy": 0})
    return proj


def load(pid):
    return migrate(json.loads((pdir(pid) / "project.json").read_text(encoding="utf-8")))


def save(pid, proj):
    with _lock:
        tmp = pdir(pid) / "project.json.tmp"
        tmp.write_text(json.dumps(proj, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(pdir(pid) / "project.json")


def set_job(pid, stage=None, progress=None, error=None, running=None):
    j = JOBS.setdefault(pid, {"stage": "", "progress": 0, "error": None, "running": False})
    if stage is not None:
        j["stage"], j["progress"] = stage, 0
    if progress is not None:
        j["progress"] = round(progress, 3)
    if error is not None:
        j["error"] = error
    if running is not None:
        j["running"] = running


def default_style(w, h):
    vertical = h > w
    return {"font": "Arial", "size": 0.034 if vertical else 0.055, "color": "#ffffff",
            "outline": "#000000", "outline_w": 0.0025, "shadow": 0.4, "bold": True,
            "x": 0.5, "y": 0.72 if vertical else 0.88, "max_w": 0.86}


def create_project(src_name, data: bytes, mode=DEFAULT_MODE):
    if mode not in MODES:
        mode = DEFAULT_MODE
    pid = uuid.uuid4().hex[:10]
    d = pdir(pid)
    (d / "tts").mkdir(parents=True)
    ext = Path(src_name).suffix.lower() or ".mp4"
    (d / f"source{ext}").write_bytes(data)
    info = media.probe(d / f"source{ext}")
    proj = migrate({
        "id": pid, "name": Path(src_name).stem, "source": f"source{ext}", "mode": mode,
        "video": info, "status": "processing",
        "settings": {"orig_volume": 0.25, "voice_volume": 1.0},
        "style": default_style(info["width"], info["height"]),
        "speakers": [], "segments": [], "covers": [], "export": None,
    })
    save(pid, proj)
    threading.Thread(target=process, args=(pid,), daemon=True).start()
    return proj


def create_blank(name, w, h, mode=DEFAULT_MODE):
    """Dự án trống: không video gốc, không tự xử lý – dùng như trình cắt ghép.
    Tạo 1 video đen câm 1s làm 'nguồn' giữ chỗ để các phần khác (xem trước, xuất) chạy bình thường."""
    if mode not in MODES:
        mode = DEFAULT_MODE
    w, h = int(w) // 2 * 2, int(h) // 2 * 2
    pid = uuid.uuid4().hex[:10]
    d = pdir(pid)
    (d / "tts").mkdir(parents=True)
    (d / "media").mkdir()
    media.run(["-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r=30:d=1", "-c:v", "libx264",
               "-pix_fmt", "yuv420p", "source.mp4"], cwd=d)
    (d / "preview.mp4").write_bytes((d / "source.mp4").read_bytes())
    media.thumbnail(d / "source.mp4", d / "thumb.jpg", ss=0)
    proj = migrate({
        "id": pid, "name": (name or "").strip() or "Dự án mới", "source": "source.mp4", "mode": mode,
        "blank": True, "clips": [],
        "video": {"duration": 1.0, "width": w, "height": h, "has_audio": False, "fps": 30},
        "canvas": {"w": w, "h": h, "fit": "blur", "zoom": 1, "ox": 0, "oy": 0},
        "status": "ready",
        "settings": {"orig_volume": 1.0, "voice_volume": 1.0},
        "style": default_style(w, h),
        "speakers": [], "segments": [], "covers": [], "export": None,
    })
    save(pid, proj)
    return proj


def flatten_timeline(pid):
    """Dự án trống: ghép track video chính (đúng thứ tự cắt ghép) thành 1 video gốc mới,
    rồi chạy quy trình thường (nhận dạng giọng -> dịch -> đọc giọng). Sticker / chữ / âm thanh giữ nguyên trên timeline."""
    set_job(pid, "Đang ghép timeline thành video gốc", running=True, error="")
    try:
        proj, d = load(pid), pdir(pid)
        clips = [c for c in proj["clips"] if _clip_len(c) > 0.04]
        if not clips:
            raise RuntimeError("Track video chính đang trống – hãy thêm video vào timeline trước")
        cv = proj["canvas"]
        CW, CH = int(cv["w"]) // 2 * 2, int(cv["h"]) // 2 * 2
        mode = "fill" if cv.get("fit") == "fill" else cv.get("fit", "blur")
        pick = "max" if mode == "fill" else "min"
        inputs, fc, parts = [], [], []
        for j, c in enumerate(clips):
            a, b, L = float(c["in"]), float(c["out"]), _clip_len(c)
            is_img = c.get("media") == "image"
            inputs += (["-loop", "1", "-t", f"{L:.3f}"] if is_img else []) + ["-i", c["path"]]
            frz, tempo, rev = c.get("freeze"), _atempo(_spd(c)), ",areverse" if c.get("reverse") else ""
            vtrim = (f"trim=start={a:.3f},setpts=PTS-STARTPTS,trim=end_frame=1,tpad=stop_mode=clone:stop_duration={L:.3f}"
                     if frz else f"trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS")
            look = _look({**c, "speed": 1, "reverse": False}) if is_img else _look(c)
            trim = ",".join(x for x in ("" if is_img else vtrim, look.lstrip(",")) if x)
            trim = trim + "," if trim else ""
            bg = (f"[fb{j}]scale={max(CW // 8 // 2 * 2, 16)}:{max(CH // 8 // 2 * 2, 16)}:force_original_aspect_ratio=increase:flags=fast_bilinear,crop={max(CW // 8 // 2 * 2, 16)}:{max(CH // 8 // 2 * 2, 16)},boxblur=3:2,scale={CW}:{CH}:flags=bilinear[fbb{j}]"
                  if mode == "blur" else
                  f"[fb{j}]scale={CW}:{CH},drawbox=x=0:y=0:w={CW}:h={CH}:color=black:t=fill[fbb{j}]")
            fc += [f"[{j}:v]{trim}fps=30,split[fb{j}][ff{j}]", bg,
                   f"[ff{j}]scale=w='trunc(iw*{pick}({CW}/iw,{CH}/ih)/2)*2':h=-2[fff{j}]",
                   f"[fbb{j}][fff{j}]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[pv{j}]"]
            if not is_img and not frz and c.get("has_audio", True):
                fc.append(f"[{j}:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS{rev}{tempo},"
                          f"volume={float(c.get('volume', 1)):.2f},{AFMT}[pa{j}]")
            else:
                fc.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{L:.3f},{AFMT}[pa{j}]")
        _join(fc, clips, 30, "[v]", "[a]")
        (d / "flatten.txt").write_text(";\n".join(fc), encoding="utf-8")
        name = f"source_tl{uuid.uuid4().hex[:6]}.mp4"
        media.run([*inputs, "-/filter_complex", "flatten.txt", "-map", "[v]", "-map", "[a]",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "192k",
                   "-movflags", "+faststart", name], cwd=d)
        old = proj["source"]
        proj.update(source=name, video=media.probe(d / name), blank=False, clips=[], segments=[], speakers=[],
                    covers=[], status="processing", export=None)
        proj["settings"]["orig_volume"] = 0.25           # như dự án thường: tiếng gốc nhỏ lại dưới giọng đọc
        proj["canvas"].update(fit="blur", zoom=1, ox=0, oy=0)
        save(pid, migrate(proj))
        if old.startswith("source") and old != name:
            (d / old).unlink(missing_ok=True)
    except Exception as e:
        traceback.print_exc()
        set_job(pid, "Lỗi ghép timeline", running=False, error=str(e))
        return
    process(pid)


# ---------------- đoán giới tính theo cao độ (F0) ----------------
def _f0(chunk, sr=16000):
    vals = []
    n = int(0.04 * sr)
    for i in range(0, len(chunk) - n, n):
        f = chunk[i:i + n].astype(np.float32)
        f -= f.mean()
        if np.sqrt((f ** 2).mean()) < 300:  # bỏ khung im lặng
            continue
        ac = np.correlate(f, f, "full")[n - 1:]
        lo, hi = sr // 400, sr // 70
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.3 * ac[0]:
            vals.append(sr / k)
    return float(np.median(vals)) if vals else 0.0


def _speaker(gid, lang):
    i = 0 if gid == "male" else 1
    return {"id": gid, "name": "Nhân vật Nam" if gid == "male" else "Nhân vật Nữ",
            "voice": default_for(gid, lang), "color": SPEAKER_COLORS[i], "rate": 0}


def assign_speakers(proj, wav16):
    with wave.open(str(wav16)) as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    f0s = [_f0(pcm[int(s["start"] * 16000):int(s["end"] * 16000)]) for s in proj["segments"]]
    voiced = sorted(f for f in f0s if f > 0)
    # Có 2 nhóm cao độ rõ rệt -> tách tại khoảng trống lớn nhất (tương đối); nếu không -> ngưỡng 165Hz
    cut = 165.0
    if len(voiced) >= 2 and voiced[-1] / voiced[0] > 1.3:
        gaps = [(voiced[i + 1] / voiced[i], i) for i in range(len(voiced) - 1)]
        g, i = max(gaps)
        if g > 1.12:
            cut = (voiced[i] + voiced[i + 1]) / 2
    for s, f0 in zip(proj["segments"], f0s):
        s["speaker"] = "female" if f0 > cut else "male"
        s["f0"] = round(f0)
    lang = MODES[proj["mode"]]["dst"]
    used = {s["speaker"] for s in proj["segments"]} or {"male"}
    proj["speakers"] = [_speaker(g, lang) for g in ("male", "female") if g in used]


# ---------------- giọng đọc + khớp thời gian ----------------
def _slot(proj, seg):
    segs = sorted(proj["segments"], key=lambda s: s["start"])
    nxt = [s["start"] for s in segs if s["start"] > seg["start"] + 0.01]
    end = nxt[0] if nxt else proj["video"]["duration"]
    return max(end - seg["start"] - 0.05, 0.3)


def voice_of(proj, seg):
    if seg.get("voice"):
        return seg["voice"]
    sp = next((p for p in proj["speakers"] if p["id"] == seg.get("speaker")), None)
    return sp["voice"] if sp else default_for("male", MODES[proj["mode"]]["dst"])


def synth_segment(pid, proj, seg, variant=0):
    d = pdir(pid)
    text = (seg.get("dst") or "").strip()
    if not text:
        seg.update(audio=None, audio_dur=0, tempo=1)
        return seg
    voice, emo = voice_of(proj, seg), seg.get("emotion", "neutral")
    sp = next((p for p in proj["speakers"] if p["id"] == seg.get("speaker")), {})
    rate = int(seg.get("rate", 0)) + int(sp.get("rate", 0))
    key = hashlib.md5(f"{text}|{voice}|{emo}|{rate}|{variant}".encode()).hexdigest()[:12]
    ext = tts.EXT.get(voice.partition(":")[0], "mp3")
    raw_src, raw_wav = d / "tts" / f"{key}_src.{ext}", d / "tts" / f"{key}.wav"
    if not raw_wav.exists():
        tts.synth(text, voice, raw_src, emo, rate)
        media.to_wav(raw_src, raw_wav)
    dur = media.wav_duration(raw_wav)
    slot = _slot(proj, seg)
    tempo = min(max(dur / slot, 1.0), MAX_TEMPO)
    fit = d / "tts" / f"{key}_t{int(tempo * 100)}.wav"
    if not fit.exists():
        media.to_wav(raw_wav, fit, tempo)
    fdur = media.wav_duration(fit)
    seg.update(audio=f"tts/{fit.name}", audio_dur=round(fdur, 3), tempo=round(tempo, 2),
               overflow=round(max(fdur - slot, 0), 2))
    return seg


# ---------------- quy trình chính ----------------
def process(pid):
    set_job(pid, "Đang tách âm thanh", running=True, error="")
    try:
        proj, d = load(pid), pdir(pid)
        cfg = MODES[proj["mode"]]
        media.extract_audio(d / proj["source"], d / "audio16k.wav")
        set_job(pid, "Đang tạo bản xem trước")
        media.preview_proxy(d / proj["source"], d / "preview.mp4")
        media.thumbnail(d / proj["source"], d / "thumb.jpg")

        set_job(pid, f"Đang nhận dạng giọng {cfg['src_name']} (lần đầu sẽ tải model)")
        segs = asr.transcribe(d / "audio16k.wav", cfg["src"], cfg["asr_model"], cfg["asr_prompt"],
                              lambda p: set_job(pid, progress=p), proj["video"]["duration"])
        proj["segments"] = [{"id": i + 1, **s, "dst": "", "emotion": "neutral"} for i, s in enumerate(segs)]
        save(pid, proj)

        if not VOICES:
            set_job(pid, "Đang nạp giọng đọc")
            from . import voices
            voices.load()
        set_job(pid, "Đang nhận diện người nói (Nam/Nữ)")
        assign_speakers(proj, d / "audio16k.wav")
        save(pid, proj)

        set_job(pid, f"Đang dịch sang {cfg['dst_name']} bằng Claude")
        try:
            translate.translate_segments(proj["segments"], cfg, lambda p: set_job(pid, progress=p), proj.get("name", ""))
        except Exception as e:  # vẫn cho người dùng sửa tay
            JOBS[pid]["error"] = f"Dịch lỗi: {e}"
        # Claude có thể sửa giới tính người nói -> đảm bảo danh sách nhân vật đủ
        have = {p["id"] for p in proj["speakers"]}
        for g in ("male", "female"):
            if g in {s["speaker"] for s in proj["segments"]} and g not in have:
                proj["speakers"].append(_speaker(g, cfg["dst"]))
        save(pid, proj)

        try:                                            # chữ cứng trên hình -> che mờ + chữ Việt
            from . import ocr
            ocr.detect(pid, lambda p: set_job(pid, progress=p), lambda m: set_job(pid, m))
            proj["covers"] = load(pid)["covers"]
        except Exception as e:
            traceback.print_exc()
            JOBS[pid]["error"] = f"Dò chữ trên video lỗi: {e}"

        set_job(pid, "Đang đọc giọng")
        n = len(proj["segments"])
        for i, s in enumerate(proj["segments"]):
            try:
                synth_segment(pid, proj, s)
            except Exception as e:
                s["tts_error"] = str(e)[:200]
            set_job(pid, progress=(i + 1) / max(n, 1))
        proj["status"] = "ready"
        save(pid, proj)
        set_job(pid, "Xong", running=False)
    except Exception as e:
        traceback.print_exc()
        proj = load(pid)
        proj["status"] = "error"
        save(pid, proj)
        set_job(pid, "Lỗi", running=False, error=str(e))


def update_clean_preview(pid):
    """Bản xem trước (preview.mp4) đã xoá chữ trong các lớp che "erase" -> editor phát bản này."""
    from . import erase
    proj, d = load(pid), pdir(pid)
    fps = media.probe(d / "preview.mp4").get("fps") or 30
    name = erase.cached(d, "preview_clean", "preview.mp4", proj["covers"], fps, crf=26,
                        progress=lambda p: set_job(pid, progress=p), duration=proj["video"]["duration"])
    proj = load(pid)
    proj["clean_preview"] = name
    proj["clean_key"] = erase._key(proj["covers"], "preview.mp4") if name else None
    save(pid, proj)
    return name


# ---------------- xuất video ----------------
def _ass_color(hexc, alpha=0):
    h = hexc.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def _ass_time(t):
    t = max(t, 0)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def timeline_pieces(proj, a, b):
    """Khoảng thời gian GỐC [a,b) -> các mảnh thời gian TIMELINE (theo track video chính)."""
    out, t = [], 0.0
    for c in proj["clips"]:
        L = _clip_len(c)
        if _carries_src(c):
            s, e = max(a, float(c["in"])), min(b, float(c["out"]))
            if e > s:
                sp = _spd(c)
                out.append((t + (s - float(c["in"])) / sp, t + (e - float(c["in"])) / sp))
        t += L
    return out


def write_ass(proj, path):
    """Phụ đề vẽ trên KHUNG XUẤT, thời gian theo timeline (đã tính tách / chèn / xóa đoạn)."""
    W, H, st = proj["canvas"]["w"], proj["canvas"]["h"], proj["style"]
    size = round(st["size"] * H)
    margin = round((1 - st.get("max_w", 0.86)) / 2 * W)
    box = st.get("bg") == "box"                         # nền hộp màu sau phụ đề
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{st['font']},{size},{_ass_color(st['color'])},&H000000FF,{_ass_color(st.get('bg_color', '#000000'), round((1 - st.get('bg_op', 0.6)) * 255)) if box else _ass_color(st['outline'])},&H80000000,{-1 if st.get('bold') else 0},0,0,0,100,100,0,0,{3 if box else 1},{size * st.get('bg_pad', 0.45) * 0.6 if box else st['outline_w'] * H:.1f},{st['shadow'] * size / 20:.1f},5,{margin},{margin},10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    x, y = round(st["x"] * W), round(st["y"] * H)
    lines = []
    if not proj.get("hide_subs"):
        for s in sorted(proj["segments"], key=lambda s: s["start"]):
            if s["id"] in proj.get("hide_seg_ids", ()):
                continue
            text = tts.strip_tags(s.get("dst") or "").replace("\n", "\\N").replace("{", "(").replace("}", ")")
            if not text:
                continue
            for a, b in timeline_pieces(proj, s["start"], s["end"]):
                lines.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Default,,0,0,0,,"
                             f"{{\\pos({x},{y})}}{text}")
    styles, tl = _text_events(proj, W, H)
    head = head.replace("\n\n[Events]", "\n" + "".join(styles) + "\n[Events]")
    lines += tl
    Path(path).write_text(head + "\n".join(lines) + "\n", encoding="utf-8-sig")


def write_cover_ass(proj, path):
    """Chữ đã dịch nằm trên lớp che: vẽ trên khung VIDEO GỐC, theo thời gian gốc (dính theo lớp che khi cắt ghép)."""
    W, H = proj["video"]["width"], proj["video"]["height"]
    styles, lines = [], []
    for i, c in enumerate(proj["covers"]):
        txt = (c.get("text") or "").strip().replace("\n", "\\N").replace("{", "(").replace("}", ")")
        if not txt:
            continue
        size = max(round(c.get("fs", 0.04) * H), 6)
        styles.append(f"Style: C{i},{c.get('tfont', 'Arial')},{size},{_ass_color(c.get('tcolor', '#ffffff'))},&H000000FF,"
                      f"{_ass_color('#000000')},&H80000000,-1,0,0,0,100,100,0,0,1,{max(size * 0.06, 1):.1f},{size * 0.04:.1f},5,0,0,0,1\n")
        x, y = round((c["x"] + c["w"] / 2) * W), round((c["y"] + c["h"] / 2) * H)
        lines.append(f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(c['end'])},C{i},,0,0,0,,{{\\pos({x},{y})}}{txt}")
    if not lines:
        return False
    Path(path).write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{"".join(styles)}
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(lines) + "\n", encoding="utf-8-sig")
    return True


def _text_events(proj, W, H):
    """Khối chữ / tiêu đề tự nhập (không đọc giọng): mỗi khối 1 style riêng + hiệu ứng xuất hiện."""
    styles, lines = [], []
    order = {t["id"]: i for i, t in enumerate(proj.get("tracks") or [])}
    texts = sorted(proj.get("texts", []), key=lambda t: -order.get(t.get("row"), 0))   # track trên cùng vẽ sau
    for i, t in enumerate(texts):
        txt = (t.get("text") or "").replace("\n", "\\N").replace("{", "(").replace("}", ")")
        if not txt.strip():
            continue
        size = max(round(t.get("size", 0.08) * H), 4)
        box = bool(t.get("bg_on"))
        alpha = round((1 - t.get("bg_op", 0.6)) * 255)
        oc = _ass_color(t.get("bg", "#000000"), alpha) if box else _ass_color(t.get("outline", "#000000"))
        bord = size * 0.18 if box else t.get("outline_w", 0.004) * H
        styles.append(f"Style: T{i},{t.get('font', 'Arial')},{size},{_ass_color(t.get('color', '#ffffff'))},&H000000FF,{oc},"
                      f"&H80000000,{-1 if t.get('bold') else 0},{-1 if t.get('italic') else 0},0,0,100,100,"
                      f"0,0,{3 if box else 1},{bord:.1f},{t.get('shadow', 0) * size / 10:.1f},5,0,0,0,1\n")
        x, y = round(t.get("x", 0.5) * W), round(t.get("y", 0.2) * H)
        a, b, anim = float(t["start"]), float(t["end"]), t.get("anim", "none")
        tag = f"\\pos({x},{y})"
        if anim == "fade":
            tag += "\\fad(350,350)"
        elif anim == "pop":
            tag += "\\fad(120,200)\\fscx20\\fscy20\\t(0,220,\\fscx115\\fscy115)\\t(220,340,\\fscx100\\fscy100)"
        elif anim == "slide":
            tag = f"\\move({x},{y + round(0.08 * H)},{x},{y},0,350)\\fad(350,250)"
        elif anim == "zoom":
            tag += f"\\fad(200,200)\\t(0,{int((b - a) * 1000)},\\fscx118\\fscy118)"
        lines.append(f"Dialogue: 1,{_ass_time(a)},{_ass_time(b)},T{i},,0,0,0,,{{{tag}}}{txt}")
    return styles, lines


def build_voice_track(pid, proj, out):
    """Giọng đọc trộn sẵn theo THỜI GIAN VIDEO GỐC."""
    sr, dur = 24000, proj["video"]["duration"]
    mix = np.zeros(int((dur + 2) * sr), dtype=np.float32)
    for s in proj["segments"]:
        if not s.get("audio") or s.get("mute"):
            continue
        with wave.open(str(pdir(pid) / s["audio"])) as w:
            a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
        a *= float(s.get("volume", 1.0))
        i = int(s["start"] * sr)
        a = a[:max(len(mix) - i, 0)]
        mix[i:i + len(a)] += a
    pcm = np.clip(mix, -32768, 32767).astype(np.int16)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def _mask(path, w, h, feather):
    from PIL import Image, ImageDraw, ImageFilter
    f = max(int(feather), 1)
    img = Image.new("L", (w, h), 0)
    ImageDraw.Draw(img).rectangle([f, f, w - f - 1, h - f - 1], fill=255)
    img.filter(ImageFilter.GaussianBlur(f / 2)).save(path)


def _edge_mask(path, w, h, core, f):
    """Mặt nạ lớp che: lõi (x, y, w, h) đặc 255, ra ngoài lõi giảm tuyến tính về 0 trong f px."""
    from PIL import Image
    import numpy as np
    x, y, bw, bh = core
    f = max(f, 0.001)
    dx = np.maximum(np.maximum(x - (np.arange(w) + 0.5), (np.arange(w) + 0.5) - (x + bw)), 0)
    dy = np.maximum(np.maximum(y - (np.arange(h) + 0.5), (np.arange(h) + 0.5) - (y + bh)), 0)
    m = np.clip(1 - np.maximum.outer(dy, dx) / f, 0, 1)
    Image.fromarray((m * 255).astype("uint8"), "L").save(path)


_FONT_FILES = {"Arial": ("arial", "arialbd"), "Tahoma": ("tahoma", "tahomabd"), "Segoe UI": ("segoeui", "segoeuib"),
               "Verdana": ("verdana", "verdanab"), "Times New Roman": ("times", "timesbd")}


def _text_w(text, font, size, bold):
    """Đo bề rộng chữ (px) bằng font thật của Windows; không có font thì ước lượng."""
    try:
        from PIL import ImageFont
        f = ImageFont.truetype(f"C:/Windows/Fonts/{_FONT_FILES.get(font, _FONT_FILES['Arial'])[1 if bold else 0]}.ttf", size)
        return f.getlength(text)
    except Exception:
        return len(text) * size * 0.52


def _sub_box_xy(proj, W, H, bw, bh):
    S = proj["style"]
    return (max(min(round(S["x"] * W - bw / 2), W - bw), 0) // 2 * 2,
            max(min(round(S["y"] * H - bh / 2), H - bh), 0) // 2 * 2)


def _sub_blur_boxes(proj, W, H):
    """Khung kính mờ cho từng câu phụ đề, gom các câu cùng cỡ khung -> ít bộ lọc."""
    S = proj["style"]
    size = round(S["size"] * H)
    maxw = (1 - 2 * round((1 - S.get("max_w", 0.86)) / 2 * W) / W) * W
    pad = S.get("bg_pad", 0.45) * size
    groups = {}
    for s in proj["segments"]:
        if s["id"] in proj.get("hide_seg_ids", ()):
            continue
        text = tts.strip_tags(s.get("dst") or "").strip()
        if not text:
            continue
        lines = [ln for ln in text.split("\n") if ln.strip()]
        n, w = 0, 0
        for ln in lines:
            lw = _text_w(ln, S["font"], size, S.get("bold"))
            k = max(1, -(-int(lw) // int(maxw)))
            n += k
            w = max(w, min(lw / k * 1.08, maxw))
        bw = min(int(w + 2 * pad) // 8 * 8 + 8, W // 2 * 2)
        bh = min(int(n * size * 1.25 + 2 * pad) // 4 * 4 + 4, H // 2 * 2)
        groups.setdefault((bw, bh), []).extend(timeline_pieces(proj, s["start"], s["end"]))
    return [(bw, bh, spans) for (bw, bh), spans in groups.items()]


def _spd(c):
    return 1.0 if c.get("freeze") else min(max(float(c.get("speed") or 1), 0.1), 10.0)


def _clip_len(c):
    """Độ dài trên timeline: đoạn [in,out] trong file chia cho tốc độ (đóng băng: out-in là thời gian đứng yên)."""
    return max((float(c["out"]) - float(c["in"])) / _spd(c), 0.04)


def _carries_src(c):
    """Đoạn gốc bình thường mới mang phụ đề / giọng đọc (quay ngược, đóng băng thì bỏ)."""
    return c["kind"] == "source" and not c.get("freeze") and not c.get("reverse")


def _atempo(sp):
    """atempo chỉ nhận 0.5–2 mỗi lần -> xâu chuỗi nhiều bộ lọc."""
    if abs(sp - 1) < 1e-3:
        return ""
    parts = []
    while sp > 2:
        parts.append("atempo=2"); sp /= 2
    while sp < 0.5:
        parts.append("atempo=0.5"); sp /= 0.5
    parts.append(f"atempo={sp:.4f}")
    return "," + ",".join(parts)


def _look(c):
    """Bộ lọc hình cho 1 đoạn: tốc độ, quay ngược, crop, lật, xoay."""
    f = []
    if c.get("reverse"):
        f.append("reverse")
    sp = _spd(c)
    if abs(sp - 1) > 1e-3:
        f.append(f"setpts=PTS/{sp:.4f}")
    cr = c.get("crop") or {}
    l, t, r, b = (min(max(float(cr.get(k, 0)), 0), 0.45) for k in "ltrb")
    if l or t or r or b:
        f.append(f"crop=trunc(iw*{1 - l - r:.4f}/2)*2:trunc(ih*{1 - t - b:.4f}/2)*2:iw*{l:.4f}:ih*{t:.4f}")
    if c.get("flipH"):
        f.append("hflip")
    if c.get("flipV"):
        f.append("vflip")
    rot = int(c.get("rotate") or 0) % 360
    f += {90: ["transpose=1"], 180: ["hflip", "vflip"], 270: ["transpose=2"]}.get(rot, [])
    return ("," + ",".join(f)) if f else ""


# Chuyển cảnh giữa 2 đoạn trên track chính (FFmpeg xfade). Lưu ở đoạn SAU: clip["tr"] = {"type", "dur"}.
TRANSITIONS = {"fade", "fadeblack", "fadewhite", "dissolve", "fadegrays", "wipeleft", "wiperight", "wipeup", "wipedown",
               "slideleft", "slideright", "slideup", "slidedown", "smoothleft", "smoothright", "smoothup", "smoothdown",
               "coverleft", "coverright", "revealleft", "revealright", "circleopen", "circleclose", "radial", "rectcrop",
               "diagtl", "diagbr", "horzopen", "vertopen", "zoomin", "pixelize", "hblur", "squeezeh", "squeezev",
               "distance", "hlwind", "hrwind"}


def _tr(clips, j):
    """(kiểu, thời lượng) chuyển cảnh vào đoạn j, hoặc None. Không dài quá 3 giây / 90% đoạn trước."""
    t = clips[j].get("tr") if j else None
    if not t or t.get("type") not in TRANSITIONS:
        return None
    d = min(float(t.get("dur") or 0.5), 3.0, _clip_len(clips[j - 1]) * 0.9)
    return (t["type"], d) if d >= 0.1 else None


def _join(fc, clips, fps, vout, aout):
    """Nối [pv*] / [pa*] thành 1 hình + 1 tiếng. Có chuyển cảnh: đoạn sau được đệm khung đầu đứng yên đúng d giây
    rồi xfade đè lên d giây cuối của đoạn trước -> tổng thời lượng KHÔNG đổi, phụ đề / giọng đọc không bị lệch."""
    n = len(clips)
    fc.append("".join(f"[pa{j}]" for j in range(n)) + f"concat=n={n}:v=0:a=1{aout}")
    if not any(_tr(clips, j) for j in range(n)):
        fc.append("".join(f"[pv{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0{vout}")
        return
    for j in range(n):
        fc.append(f"[pv{j}]fps={fps},settb=AVTB,format=yuv420p[pq{j}]")
    cur, acc = "[pq0]", _clip_len(clips[0])
    for j in range(1, n):
        nxt, t = f"[xj{j}]" if j < n - 1 else vout, _tr(clips, j)
        if t:
            typ, d = t
            fc.append(f"[pq{j}]tpad=start_mode=clone:start_duration={d:.3f}[pp{j}]")
            fc.append(f"{cur}[pp{j}]xfade=transition={typ}:duration={d:.3f}:offset={acc - d:.3f}{nxt}")
        else:
            fc.append(f"{cur}[pq{j}]concat=n=2:v=1:a=0{nxt}")
        cur, acc = nxt, acc + _clip_len(clips[j])


AFMT = "aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo"


EXPORTS = PROJECTS.parent / "exports"


def safe_name(name, maxlen=80):
    """Tên file an toàn cho Windows và URL: bỏ # ? % & và ký tự cấm, gọn độ dài."""
    name = re.sub(r"[\\/:*?'\"<>|#%&{}$!@+`=\x00-\x1f]", "", name)
    name = re.sub(r"\s+", "_", name).strip("._ ")
    return name[:maxlen].rstrip("._ ") or "video"


QUALITY_CRF = {"low": 28, "medium": 23, "high": 20, "best": 17}
SPEED_PRESET = {"fast": "superfast", "balanced": "veryfast", "small": "medium"}
FORMATS = {"mp4": ".mp4", "hevc": ".mp4", "webm": ".webm", "mp3": ".mp3"}


def export_opts(o=None):
    """Chuẩn hóa tùy chọn xuất từ hộp thoại (giá trị lạ -> mặc định)."""
    o = dict(o or {})
    pick = lambda k, ok, df: o.get(k) if o.get(k) in ok else df
    return {
        "name": (o.get("name") or "").strip(),
        "height": int(o.get("height") or 0) if str(o.get("height") or 0).isdigit() else 0,
        "fps": int(o.get("fps") or 0) if str(o.get("fps") or 0).isdigit() else 0,
        "quality": pick("quality", QUALITY_CRF, "high"),
        "speed": pick("speed", SPEED_PRESET, "fast"),
        "format": pick("format", FORMATS, "mp4"),
        "abitrate": pick("abitrate", (128, 192, 320), 192),
        "loudnorm": bool(o.get("loudnorm")),
        "burn_subs": o.get("burn_subs", True) is not False,
        "srt": bool(o.get("srt")),
    }


def _srt_time(t):
    t = max(t, 0)
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(proj, path):
    items = []
    for s in sorted(proj["segments"], key=lambda s: s["start"]):
        if s["id"] in proj.get("hide_seg_ids", ()):
            continue
        text = tts.strip_tags(s.get("dst") or "").strip()
        if text:
            items += [(a, b, text) for a, b in timeline_pieces(proj, s["start"], s["end"])]
    Path(path).write_text("".join(f"{i}\n{_srt_time(a)} --> {_srt_time(b)}\n{t}\n\n"
                                  for i, (a, b, t) in enumerate(items, 1)), encoding="utf-8-sig")


def _unique(folder, name):
    dst, stem, ext, n = folder / name, Path(name).stem, Path(name).suffix, 1
    while dst.exists():
        dst = folder / f"{stem} ({n}){ext}"; n += 1
    return dst


def export(pid, opts=None):
    opts = export_opts(opts)
    set_job(pid, "Đang xuất video", running=True, error="")
    try:
        proj, d = load(pid), pdir(pid)
        W, H = proj["video"]["width"], proj["video"]["height"]          # khung video gốc (lớp che)
        cv = proj["canvas"]
        CW, CH = int(cv["w"]) // 2 * 2, int(cv["h"]) // 2 * 2              # khung xuất
        fps = proj["video"].get("fps") or 30
        st = dict(proj["settings"])
        tstate = proj.get("trackState") or {}
        flag = lambda k, f: bool((tstate.get(k) or {}).get(f))
        if flag("voice", "muted"):
            st["voice_volume"] = 0
        main_muted = flag("main", "muted")
        if main_muted:
            st["orig_volume"] = 0
        # track chung: mỗi khối mang "row" = id track; dự án cũ chưa có row thì dùng tên track kiểu cũ
        row = lambda it, old: it.get("row") or old
        proj["hide_subs"] = not opts["burn_subs"]
        proj["hide_seg_ids"] = {s["id"] for s in proj["segments"] if flag(row(s, "subs"), "hidden")}
        proj["covers"] = [c for c in proj["covers"] if not flag(row(c, "covers"), "hidden")]
        proj["overlays"] = [o for o in proj["overlays"] if not flag(row(o, f"ovl{o.get('track', 1)}"), "hidden")]
        proj["texts"] = [t for t in proj.get("texts", []) if not flag(t.get("row", ""), "hidden")]
        proj["sfx"] = [s for s in proj["sfx"] if not flag(row(s, f"sfx{s.get('track', 1)}"), "muted")]
        clips = [c for c in proj["clips"] if _clip_len(c) > 0.04]
        if not clips:
            raise RuntimeError("Track video chính đang trống")
        total = sum(_clip_len(c) for c in clips)

        set_job(pid, "Đang trộn giọng đọc")
        build_voice_track(pid, proj, d / "voice_mix.wav")
        write_ass(proj, d / "subs.ass")

        inputs, fc = ["-i", proj["source"], "-i", "voice_mix.wav"], []
        nin = 2

        def add_input(*args):
            nonlocal nin
            inputs.extend(args)
            nin += 1
            return nin - 1

        # ---- Tầng A: video gốc theo thời gian gốc: lớp che + phụ đề + giọng đọc ----
        v = "[0:v]"
        from . import erase
        if erase.erase_covers(proj["covers"]):         # xoá chữ (vẽ lại nền) trước, rồi mới tới lớp làm mờ
            set_job(pid, "Đang xoá chữ trên video")
            clean = erase.cached(d, "clean", proj["source"], proj["covers"], fps, crf=16,
                                 progress=lambda p: set_job(pid, progress=p), duration=proj["video"]["duration"])
            v = f"[{add_input('-i', clean)}:v]"
            set_job(pid, "Đang xuất video")
        for i, c in enumerate([c for c in proj["covers"] if c.get("mode") != "erase"]):
            # viền mềm toả RA NGOÀI khung: lõi che kín đúng khung đã vẽ (chữ sát mép không bị lộ)
            bw, bh = max(int(c["w"] * W), 4), max(int(c["h"] * H), 4)
            f = int(c.get("feather", 0.3) * min(bw, bh) / 2)
            x0, y0 = max(int(c["x"] * W) - f, 0), max(int(c["y"] * H) - f, 0)
            x1, y1 = min(int(c["x"] * W) + bw + f, W), min(int(c["y"] * H) + bh + f, H)
            cx, cy = x0 // 2 * 2, y0 // 2 * 2
            cw, ch = max((x1 - cx) // 2 * 2, 4), max((y1 - cy) // 2 * 2, 4)
            _edge_mask(d / f"mask{i}.png", cw, ch, (int(c["x"] * W) - cx, int(c["y"] * H) - cy, bw, bh), f)
            # chỉ làm mờ đúng đoạn lớp che hiện (trim) -> nhiều lớp che không làm xuất chậm
            a0, a1 = float(c["start"]), float(c["end"])
            k = add_input("-loop", "1", "-t", f"{a1 + 0.5:.3f}", "-i", f"mask{i}.png")
            sigma = max(c.get("blur", 0.012) * H, 1)
            fc += [f"{v}split[cvb{i}][cvc{i}]",
                   f"[cvc{i}]trim=start={a0:.3f}:end={a1:.3f},crop={cw}:{ch}:{cx}:{cy},gblur=sigma={sigma:.1f}:steps=2,"
                   f"eq=brightness={-c.get('darken', 0.15):.2f},format=yuva420p[cvx{i}]",
                   f"[{k}:v]format=gray,scale={cw}:{ch}[cvm{i}]",
                   f"[cvx{i}][cvm{i}]alphamerge[cva{i}]",
                   f"[cvb{i}][cva{i}]overlay={cx}:{cy}:eof_action=pass:"
                   f"enable='between(t,{c['start']:.2f},{c['end']:.2f})'[cv{i}]"]
            v = f"[cv{i}]"
        if write_cover_ass(proj, d / "covers.ass"):
            fc.append(f"{v}subtitles=covers.ass[cvt]")
            v = "[cvt]"
        fc.append(f"{v}setsar=1,fps={fps},format=yuv420p[srcv]")
        # tiếng gốc và giọng đọc tách riêng -> âm lượng từng đoạn chỉ tác động lên tiếng gốc
        if proj["video"]["has_audio"]:
            fc.append(f"[0:a]volume={st['orig_volume']:.2f},{AFMT}[srcoa]")
        else:
            fc.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{proj['video']['duration']:.3f},{AFMT}[srcoa]")
        fc.append(f"[1:a]volume={st['voice_volume']:.2f},{AFMT}[srcva]")

        # ---- Tầng B: track video chính – cắt / nối các đoạn ----
        src_clips = [c for c in clips if c["kind"] == "source"]
        n_src = len(src_clips)
        if n_src:
            fc.append(f"[srcv]split={n_src}" + "".join(f"[sv{i}]" for i in range(n_src)))
            fc.append(f"[srcoa]asplit={n_src}" + "".join(f"[so{i}]" for i in range(n_src)))
            fc.append(f"[srcva]apad,asplit={n_src}" + "".join(f"[sva{i}]" for i in range(n_src)))
        else:
            fc += ["[srcv]nullsink", "[srcoa]anullsink", "[srcva]anullsink"]
        def fit(src, j, mode, zoom, ox, oy):
            """Đặt 1 đoạn vào khung xuất CW×CH: nền mờ / viền đen / phóng đầy, có phóng to + dịch."""
            pick = "max" if mode == "fill" else "min"
            sw = f"trunc(iw*{pick}({CW}/iw,{CH}/ih)*{float(zoom):.4f}/2)*2"
            bg = (f"[fb{j}]scale={max(CW // 8 // 2 * 2, 16)}:{max(CH // 8 // 2 * 2, 16)}:force_original_aspect_ratio=increase:flags=fast_bilinear,crop={max(CW // 8 // 2 * 2, 16)}:{max(CH // 8 // 2 * 2, 16)},boxblur=3:2,scale={CW}:{CH}:flags=bilinear[fbb{j}]"
                  if mode == "blur" else
                  f"[fb{j}]scale={CW}:{CH},drawbox=x=0:y=0:w={CW}:h={CH}:color=black:t=fill[fbb{j}]")
            fc.extend([f"{src},split[fb{j}][ff{j}]", bg,
                       f"[ff{j}]scale=w='{sw}':h=-2[fff{j}]",
                       f"[fbb{j}][fff{j}]overlay=x='(W-w)/2+{float(ox) * CW:.1f}':y='(H-h)/2+{float(oy) * CH:.1f}',"
                       f"setsar=1,format=yuv420p[pv{j}]"])

        parts, si = [], 0
        for j, c in enumerate(clips):
            a, b, L = float(c["in"]), float(c["out"]), _clip_len(c)
            vol = 0.0 if main_muted else float(c.get("volume", 1))
            look, tempo, rev = _look(c), _atempo(_spd(c)), ",areverse" if c.get("reverse") else ""
            frz = c.get("freeze")
            # đóng băng: lấy 1 khung tại "in" rồi nhân bản đứng yên L giây
            vtrim = (f"trim=start={a:.3f},setpts=PTS-STARTPTS,trim=end_frame=1,tpad=stop_mode=clone:stop_duration={L:.3f}"
                     if frz else f"trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS")
            if c["kind"] == "source":
                fit(f"[sv{si}]{vtrim}{look}", j,
                    cv.get("fit", "blur"), cv.get("zoom", 1), cv.get("ox", 0), cv.get("oy", 0))
                if frz:
                    fc += [f"[so{si}]anullsink", f"[sva{si}]atrim=end_sample=1,anullsink",
                           f"anullsrc=r=44100:cl=stereo,atrim=0:{L:.3f},{AFMT}[pa{j}]"]
                else:
                    fc.append(f"[so{si}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS{rev}{tempo},volume={vol:.2f}[pao{j}]")
                    if c.get("reverse"):         # giọng đọc không phát ngược -> câm phần giọng của đoạn này
                        fc.append(f"[sva{si}]atrim=end_sample=1,anullsink")
                        fc.append(f"[pao{j}]{AFMT}[pa{j}]")
                    else:
                        fc.append(f"[sva{si}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS{tempo}[pav{j}]")
                        fc.append(f"[pao{j}][pav{j}]amix=inputs=2:normalize=0:duration=first[pa{j}]")
                si += 1
            else:
                path = c["path"]
                is_img = c.get("media") == "image"
                k = add_input(*(["-loop", "1", "-t", f"{L:.3f}"] if is_img else []), "-i", path)
                trim = "" if is_img else vtrim + ","
                fit(f"[{k}:v]{trim}fps={fps}{_look({**c, 'speed': 1, 'reverse': False}) if is_img else look}", j,
                    cv.get("fit", "blur") if cv.get("fit") != "fill" else "fill", 1, 0, 0)
                if not is_img and not frz and c.get("has_audio", True):
                    fc.append(f"[{k}:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS{rev}{tempo},volume={vol:.2f},{AFMT}[pa{j}]")
                else:
                    fc.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{L:.3f},{AFMT}[pa{j}]")
        _join(fc, clips, fps, "[mv]", "[ma]")

        # ---- Tầng C: phụ đề (trên khung xuất, thời gian timeline) rồi sticker, track dưới vẽ trước ----
        mv = "[mv]"
        if proj["style"].get("bg") == "blur":        # nền kính mờ sau phụ đề
            for j, (bw, bh, spans) in enumerate(_sub_blur_boxes(proj, CW, CH)):
                cx, cy = _sub_box_xy(proj, CW, CH, bw, bh)
                S = proj["style"]
                _mask(d / f"sbm{j}.png", bw, bh, S.get("bg_feather", 0.3) * min(bw, bh) / 2)
                k = add_input("-loop", "1", "-i", f"sbm{j}.png")
                en = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in spans)
                fc += [f"{mv}split[sbb{j}][sbc{j}]",
                       f"[sbc{j}]crop={bw}:{bh}:{cx}:{cy},gblur=sigma={max(S.get('bg_blur', 0.012) * CH, 1):.1f}:steps=2,"
                       f"eq=brightness={-S.get('bg_dark', 0.15):.2f},format=yuva420p[sbx{j}]",
                       f"[{k}:v]format=gray,scale={bw}:{bh}[sbm{j}]",
                       f"[sbx{j}][sbm{j}]alphamerge[sba{j}]",
                       f"[sbb{j}][sba{j}]overlay={cx}:{cy}:shortest=1:enable='{en}'[sbo{j}]"]
                mv = f"[sbo{j}]"
        fc.append(f"{mv}subtitles=subs.ass[msub]")
        v = "[msub]"
        for i, o in enumerate(sorted(proj["overlays"], key=lambda o: o.get("track", 1))):
            gif = o["path"].lower().endswith(".gif")
            k = add_input(*(["-ignore_loop", "0"] if gif else ["-loop", "1"]), "-i", o["path"])
            ow = max(int(o.get("w", 0.3) * CW) // 2 * 2, 2)
            op = float(o.get("opacity", 1))
            fc.append(f"[{k}:v]scale={ow}:-2,format=rgba,colorchannelmixer=aa={op:.2f}[ov{i}]")
            fc.append(f"{v}[ov{i}]overlay={int(o.get('x', 0.35) * CW)}:{int(o.get('y', 0.1) * CH)}:"
                      f"shortest=0:eof_action=pass:enable='between(t,{o['start']:.2f},{o['end']:.2f})'[vo{i}]")
            v = f"[vo{i}]"
        fc.append(f"{v}format=yuv420p[vout]")

        # ---- âm thanh hiệu ứng / nhạc ----
        amix = ["[ma]"]
        for i, s in enumerate(proj["sfx"]):
            k = add_input("-i", s["path"])
            a0, L = float(s.get("in", 0)), max(float(s["end"]) - float(s["start"]), 0.05)
            ms = int(float(s["start"]) * 1000)
            fc.append(f"[{k}:a]atrim=start={a0:.3f}:duration={L:.3f},asetpts=PTS-STARTPTS,"
                      f"volume={float(s.get('volume', 1)):.2f},{AFMT},adelay={ms}|{ms}[fx{i}]")
            amix.append(f"[fx{i}]")
        if len(amix) > 1:
            fc.append("".join(amix) + f"amix=inputs={len(amix)}:normalize=0:duration=first[aout]")
        else:
            fc.append("[ma]anull[aout]")
        (d / "filter.txt").write_text(";\n".join(fc), encoding="utf-8")

        suffix = MODES[proj["mode"]]["dst"]
        fmt = opts["format"]
        stem = safe_name(opts["name"] or f"{proj['name']}_{suffix}sub")
        out = stem + FORMATS[fmt]
        aout = "[aout]"
        if opts["loudnorm"]:
            fc.append("[aout]loudnorm=I=-14:TP=-1.5:LRA=11," + AFMT + "[aoutn]")
            aout = "[aoutn]"
        vout = "[vout]"
        post = []
        if opts["height"] and opts["height"] != CH:     # đổi độ phân giải, giữ tỉ lệ khung
            nh = opts["height"] // 2 * 2
            post.append(f"scale=-2:{nh}:flags=lanczos")
        if opts["fps"]:
            post.append(f"fps={opts['fps']}")
        if post and fmt != "mp3":
            fc.append("[vout]" + ",".join(post) + "[vexp]")
            vout = "[vexp]"
        if fmt == "mp3":                                # nhánh hình không dùng -> đổ vào nullsink
            fc.append("[vout]nullsink")
        (d / "filter.txt").write_text(";\n".join(fc), encoding="utf-8")

        ab = f"{opts['abitrate']}k"
        if fmt == "mp3":
            enc = ["-map", aout, "-c:a", "libmp3lame", "-b:a", ab]
        elif fmt == "webm":
            crf = {"low": 40, "medium": 34, "high": 31, "best": 26}[opts["quality"]]
            enc = ["-map", vout, "-map", aout, "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", str(crf),
                   "-deadline", "realtime" if opts["speed"] == "fast" else "good", "-cpu-used", "4",
                   "-row-mt", "1", "-c:a", "libopus", "-b:a", ab]
        else:
            crf = QUALITY_CRF[opts["quality"]] + (5 if fmt == "hevc" else 0)
            vc = ["-c:v", "libx265", "-tag:v", "hvc1"] if fmt == "hevc" else ["-c:v", "libx264"]
            enc = ["-map", vout, "-map", aout, *vc, "-preset", SPEED_PRESET[opts["speed"]],
                   "-crf", str(crf), "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-b:a", ab, "-movflags", "+faststart"]
        set_job(pid, "Đang render video (có thể mất vài phút)")
        media.run([*inputs, "-/filter_complex", "filter.txt", *enc, "-ar", "48000" if fmt == "webm" else "44100", "-ac", "2",
                   "-t", f"{total:.3f}", out], cwd=d)
        EXPORTS.mkdir(exist_ok=True)                    # bản sao dễ tìm: <thư mục app>/exports/
        dst = _unique(EXPORTS, out)
        import shutil
        shutil.copy2(d / out, dst)
        if opts["srt"]:
            write_srt(proj, dst.with_suffix(".srt"))
        proj = load(pid)
        proj["export"] = out
        proj["export_path"] = str(dst)
        save(pid, proj)
        set_job(pid, "Xuất xong", running=False)
    except Exception as e:
        traceback.print_exc()
        set_job(pid, "Lỗi xuất video", running=False, error=str(e))
