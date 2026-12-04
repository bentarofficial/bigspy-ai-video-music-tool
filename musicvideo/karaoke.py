"""Karaoke: the vocal guide only supplies timestamps; the instrumental is the export audio."""
import json
import math
import subprocess
from pathlib import Path

from .config import CACHE_DIR, load_env

FPS = 24
FADE = 1.0
MAX_DURATION = 480
MAX_OFFSET = 6


def ffmpeg(root: Path, *args):
    from .audio import FFMPEG

    proc = subprocess.run(
        [FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=1800,
    )
    if proc.returncode:
        raise RuntimeError("FFmpeg không xử lý được tệp hoặc cảnh đã chọn. "
                           "Kiểm tra định dạng và bản FFmpeg có bộ lọc ass/libass.")


def offset_seconds(guide, backing, sr=16000):
    """Return backing_time - guide_time, or None if mixes don't correlate."""
    import numpy as np
    from scipy.signal import correlate
    from scipy.ndimage import uniform_filter1d

    n = min(len(guide), len(backing))
    w = min(n // 3, sr * 5)
    lag = MAX_OFFSET * sr
    if w < sr:
        return None
    matches = []
    for center in (w//2, n//3, n*2//3):
        start = max(0, center - w//2)
        low, high = max(0, start-lag), min(len(backing), start+w+lag)
        x = guide[start:start+w].astype("float64")
        y = backing[low:high].astype("float64")
        if len(y) < len(x) or len(x) != w:
            continue
        # Attenuate DC and sub-bass, reduce common near-periodic drum peaks.
        x -= uniform_filter1d(x, size=129)
        y -= uniform_filter1d(y, size=129)
        e = np.r_[0, np.cumsum(y*y)]
        denom = np.sqrt(np.maximum((e[w:]-e[:-w]) * float(x@x), 1e-12))
        c = correlate(y, x, mode="valid", method="fft") / denom
        k = int(np.argmax(c))
        if c[k] >= .28:
            matches.append(((low+k-start)/sr, float(c[k])))
    if not matches:
        return None
    matches.sort(key=lambda a:a[1], reverse=True)
    first = matches[0]
    agree = [a for a,b in matches if abs(a-first[0]) < .075]
    if len(agree) < 2 and first[1] < .72:
        return None
    return round(float(np.median(agree)), 3)


def shifted_lines(lines, offset, end):
    """Keep words actually aligned to the guide. Do not pad repeats out to the beat."""
    result = []
    for line in lines:
        keep = []
        for w in line:
            s, e = w["start"] + offset, w["end"] + offset
            if e > 0 and s < end:
                keep.append({**w, "start": max(0, s), "end": min(end, max(s+.015, e))})
        if keep:
            result.append(keep)
    return sorted(result, key=lambda l:l[0]["start"])


def ass_time(seconds):
    i = round(max(0, seconds) * 100)
    return f"{i//360000}:{i//6000%60:02}:{i//100%60:02}.{i%100:02}"


def plain(text):
    return str(text).replace("\\", "＼").replace("{", "｛").replace("}", "｝").replace("\r", " ").replace("\n", " ")


def ass_text(lines, total, title):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Active,Arial,68,&H0078DFFF,&H00FFFFFF,&H00101815,&H55000000,-1,0,0,0,100,100,0,0,1,4,2,5,100,100,0,1
Style: Next,Arial,48,&H00D1DFCD,&H00D1DFCD,&H00101815,&H33000000,-1,0,0,0,100,100,0,0,1,3,1,5,100,100,0,1
Style: Count,Arial,75,&H0078DFFF,&H00FFFFFF,&H00101815,&H44000000,-1,0,0,0,100,100,0,0,1,4,1,5,100,100,0,1
Style: Title,Arial,92,&H0078DFFF,&H00FFFFFF,&H00101815,&H44000000,-1,0,0,0,100,100,0,0,1,4,2,5,100,100,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    events = []
    def add(start, end, style, y, text, width=None):
        start, end = max(0, start), min(total, end)
        if end - start < .02:
            return
        fs = r"\fs" + str(width) if width else ""
        tag = r"{\pos(960," + str(y) + ")" + fs + "}"
        events.append((start, f"Dialogue: 0,{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{tag}{text}"))

    def next_line(start, end, line):
        text = " ".join(plain(w["text"]) for w in line)
        add(start, end, "Next", 624, text, min(48, 2000 // max(1, len(text))))

    def countdown(start, line):
        period = .65
        for j in range(3):
            add(start - (3-j)*period, start - (2-j)*period, "Count", 408, str(3-j))
        next_line(start - 3*period, start, line)

    first = lines[0][0]["start"]
    add(0, min(first - 2.1, 12), "Title", 500, plain(title), min(92, 2200//max(1,len(title))))
    countdown(first, lines[0])
    for i, line in enumerate(lines):
        start = line[0]["start"]
        next_start = lines[i+1][0]["start"] if i+1 < len(lines) else total
        if next_start <= start:
            continue
        end = min(next_start, max(start+.10, line[-1]["end"]))
        sung = []
        pos = round(start*100)
        for j, w in enumerate(line):
            stop = line[j+1]["start"] if j+1 < len(line) else end
            stop = min(end, stop)
            when = max(pos, round(w["start"]*100))
            if when >= round(end*100):
                break
            if when > pos:
                sung.append(r"{\k"+str(when-pos)+r"}\h")
            tick = max(when+1, round(stop*100))
            sung.append(r"{\kf"+str(tick-when)+"}"+plain(w["text"]))
            pos = tick
        chars = sum(len(w["text"])+1 for w in line)
        add(start, min(end + .12, next_start), "Active", 495, " ".join(sung), min(68, 2200//max(1, chars)))
        if i+1 < len(lines):
            if next_start - end > 4:
                add(end+.25, next_start-2.1, "Next", 504, "♪  DẠO NHẠC  ♪")
                countdown(next_start, lines[i+1])
            else:
                next_line(start, next_start, lines[i+1])
    return header + "\n".join(item[1] for item in sorted(events))


def scene_queries(theme):
    query = theme.strip()[:95] or "spring meadow flowers"
    return list(dict.fromkeys([(query, 1), (query, 2), (query + " soft light", 1)]))


def render(root, backing_name, total, clips):
    # ASS, all inputs, and output are controlled relative filenames (safe on Windows).
    tail = "scale=1920:1080:flags=bicubic,eq=brightness=-0.045:saturation=0.86," \
           "vignette=PI/5,ass=karaoke.ass,format=yuv420p"
    if not clips:
        args = ["-f", "lavfi", "-i", "color=c=0x14322d:s=1280x720:r=24",
                "-i", backing_name, "-vf", tail, "-map", "0:v:0", "-map", "1:a:0"]
    else:
        args = []
        filters = []
        for i, clip in enumerate(clips):
            args += ["-threads", "2", "-t", f'{clip["seconds"]+.18:.3f}', "-i", clip["path"]]
            filters.append(f"[{i}:v]scale=1280:720:force_original_aspect_ratio=increase,"
                           "crop=1280:720,setsar=1,fps=24,format=yuv420p,settb=AVTB,"
                           f'trim=duration={clip["seconds"]:.3f},setpts=PTS-STARTPTS[v{i}]')
        current = "v0"
        cursor = clips[0]["seconds"]
        for i in range(1, len(clips)):
            mixed = f"mix{i}"
            filters.append(f"[{current}][v{i}]xfade=transition=fade:duration={FADE}:"
                           f"offset={cursor-FADE:.3f}[{mixed}]")
            current = mixed
            cursor += clips[i]["seconds"] - FADE
        filters.append(f"[{current}]{tail}[out]")
        args += ["-i", backing_name, "-filter_complex_threads", "2", "-filter_complex", ";".join(filters),
                 "-map", "[out]", "-map", f"{len(clips)}:a:0"]
    ffmpeg(root, *args, "-t", f"{total:.3f}", "-shortest", "-c:v", "libx264", "-threads", "4",
           "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", "rendering.mp4")
    (root / "rendering.mp4").replace(root / "karaoke.mp4")


def run(root, meta, progress):
    import os
    import soundfile as sf

    from . import lyrics
    from .pexels import Pexels

    load_env()
    backing = meta["backing"]
    ref = meta["guide"]
    progress("Đang kiểm tra beat và bản có lời…")
    for name, target in ((backing, "beat16.wav"), (ref, "guide16.wav")):
        ffmpeg(root, "-i", name, "-t", str(MAX_DURATION+1), "-vn", "-ac", "1", "-ar", "16000", target)
    sample, sr = sf.read(root / "beat16.wav", dtype="float32")
    guide, _ = sf.read(root / "guide16.wav", dtype="float32")
    total = len(sample)/sr
    if not 2 <= total <= MAX_DURATION or not 2 <= len(guide)/sr <= MAX_DURATION:
        raise ValueError("Bản beat và bản có lời phải dài 2 giây đến 8 phút.")
    shift = meta["offset"]
    if shift is None:
        shift = offset_seconds(guide, sample, sr)
        if shift is None:
            raise ValueError("Không tự khớp được hai bản. Dùng cùng bản phối hoặc nhập độ lệch thủ công; 0 nếu đã khớp.")
    progress(f"Đang canh từng chữ với Whisper (độ lệch {shift:+.3f} giây)…")
    supplied = (root / "lyrics.txt").read_text(encoding="utf-8")
    recognized = lyrics.transcribe(root / "guide16.wav", meta["model"], "vi", lyrics.lyric_hint(supplied))
    recognized, _ = lyrics.correct_with_reference(recognized, supplied, audio=root / "guide16.wav")
    lines = shifted_lines(recognized, shift, total)
    if not lines:
        raise ValueError("Chưa nhận diện được lời trên bản có giọng. Kiểm tra bản mẫu hoặc chọn model lớn hơn.")
    (root / "karaoke.ass").write_text(ass_text(lines, total, meta["title"]), encoding="utf-8")
    clips = []
    if meta["background"] == "pexels":
        progress("Đang chọn các cảnh khác nhau qua API Pexels…")
        px = Pexels(os.environ.get("PEXELS_API_KEY",""), CACHE_DIR)
        prior = set()
        for other in root.parent.glob("*/sources.json"):
            if other.parent != root and (other.parent / "karaoke.mp4").is_file():
                try:
                    prior.update(c["id"] for c in json.loads(other.read_text(encoding="utf-8")))
                except (OSError, ValueError, TypeError, KeyError):
                    pass
        clips = px.collect(scene_queries(meta["theme"]), math.ceil(total*FPS)/FPS, FADE, root, prior)
    credits = [{k:c[k] for k in ("id","url","creator","creator_url")} for c in clips]
    (root / "sources.json").write_text(json.dumps(credits, ensure_ascii=False, indent=2), encoding="utf-8")
    progress("Đang xuất video Full HD với beat không lời…")
    render(root, backing, total, clips)
    for path in [root / "beat16.wav", root / "guide16.wav", *(root / c["path"] for c in clips)]:
        path.unlink(missing_ok=True)
