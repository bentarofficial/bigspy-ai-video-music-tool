"""Tiện ích FFmpeg (dùng bản ffmpeg đóng gói sẵn trong imageio-ffmpeg)."""
import re
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
NOWIN = 0x08000000  # CREATE_NO_WINDOW


def run(args, cwd=None):
    p = subprocess.run([FFMPEG, "-hide_banner", "-y", *map(str, args)], cwd=cwd,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=NOWIN)
    if p.returncode != 0:
        raise RuntimeError("FFmpeg lỗi:\n" + p.stderr[-2000:])
    return p


def probe(path):
    p = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
    err = p.stderr
    dur = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    duration = int(dur[1]) * 3600 + int(dur[2]) * 60 + float(dur[3]) if dur else 0
    vs = re.search(r"Stream.*Video:.*?(\d{2,5})x(\d{2,5})", err)
    w, h = (int(vs[1]), int(vs[2])) if vs else (1080, 1920)
    rot = re.search(r"rotate\s*:\s*(-?\d+)|rotation of (-?[\d.]+)", err)
    if rot and abs(int(float(rot[1] or rot[2]))) in (90, 270):
        w, h = h, w
    fps = re.search(r"([\d.]+) fps", err)
    return {"duration": duration, "width": w, "height": h,
            "fps": float(fps[1]) if fps else 30.0, "has_audio": "Audio:" in err}


def extract_audio(video, out_wav, sr=16000):
    run(["-i", video, "-vn", "-ac", "1", "-ar", sr, "-c:a", "pcm_s16le", out_wav])


def to_wav(src, dst, tempo=1.0, sr=24000):
    args = ["-i", src]
    if abs(tempo - 1.0) > 0.01:
        args += ["-filter:a", f"atempo={tempo:.3f}"]
    run([*args, "-ac", "1", "-ar", sr, "-c:a", "pcm_s16le", dst])


def wav_duration(path):
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def thumbnail(video, out_jpg, ss=1.0):
    run(["-ss", f"{ss:.2f}", "-i", video, "-frames:v", "1", "-vf", "scale=320:-1", out_jpg])


def preview_proxy(video, out_mp4):
    """Bản xem trước nhẹ (H.264 + AAC) để trình duyệt phát mượt mọi định dạng."""
    run(["-i", video, "-vf", "scale='if(gt(iw,ih),-2,540)':'if(gt(iw,ih),540,-2)'",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
         "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out_mp4])
