"""Audio post-processing with a bundled ffmpeg: join blocks, speed, pitch, volume, MP3.

Changing these settings never re-runs the TTS model – only this (fast) step.
"""
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

try:
    import imageio_ffmpeg

    FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:  # pragma: no cover
    FFMPEG = "ffmpeg"

SR = 48_000
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


_RUBBERBAND = None


def has_rubberband() -> bool:
    global _RUBBERBAND
    if _RUBBERBAND is None:
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True,
                               creationflags=_NO_WINDOW, timeout=15)
            _RUBBERBAND = " rubberband " in r.stdout
        except Exception:
            _RUBBERBAND = False
    return _RUBBERBAND


def duration(path) -> float:
    info = sf.info(str(path))
    return info.frames / info.samplerate


def join(parts, dst, gap_s=0.45):
    """Concatenate block WAVs with a pause between blocks. Returns per-block (start, end) seconds."""
    chunks, spans, t = [], [], 0.0
    gap = np.zeros(int(SR * gap_s), dtype=np.float32)
    for i, p in enumerate(parts):
        data, sr = sf.read(str(p), dtype="float32", always_2d=False)
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != SR:  # should not happen with v3 Turbo; keep simple linear resample
            idx = np.linspace(0, len(data) - 1, int(len(data) * SR / sr))
            data = np.interp(idx, np.arange(len(data)), data).astype(np.float32)
        if i:
            chunks.append(gap)
            t += gap_s
        chunks.append(data)
        d = len(data) / SR
        spans.append((t, t + d))
        t += d
    out = np.concatenate(chunks) if chunks else np.zeros(1, dtype=np.float32)
    sf.write(str(dst), out, SR, subtype="PCM_16")
    return spans


def _atempo_chain(factor: float):
    """atempo only accepts 0.5–2.0 per instance; chain as needed."""
    parts = []
    while factor > 2.0:
        parts.append("atempo=2.0")
        factor /= 2.0
    while factor < 0.5:
        parts.append("atempo=0.5")
        factor /= 0.5
    if abs(factor - 1.0) > 1e-3:
        parts.append(f"atempo={factor:.5f}")
    return parts


def build_filter(speed=1.0, pitch=0.0, volume=1.0, normalize=True, target_lufs=-16):
    f = []
    r = 2 ** (float(pitch) / 12.0)
    if abs(r - 1.0) > 1e-3:
        if has_rubberband():
            # Pitch shift that keeps the voice's formants, so it doesn't sound like a cartoon.
            f.append(f"rubberband=tempo={float(speed):.5f}:pitch={r:.5f}:formant=preserved:pitchq=quality")
        else:
            f += [f"asetrate={int(SR * r)}", f"aresample={SR}"]
            f += _atempo_chain(float(speed) / r)
    else:
        f += _atempo_chain(float(speed))
    if normalize:
        f.append(f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11")
        f.append(f"aresample={SR}")
    if abs(float(volume) - 1.0) > 1e-3:
        f.append(f"volume={float(volume):.3f}")
    return ",".join(f)


def process(src, dst, speed=1.0, pitch=0.0, volume=1.0, fmt="mp3", normalize=True):
    dst = Path(dst)
    args = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src)]
    flt = build_filter(speed, pitch, volume, normalize)
    if flt:
        args += ["-af", flt]
    if fmt == "mp3":
        args += ["-c:a", "libmp3lame", "-b:a", "192k"]
    else:
        args += ["-c:a", "pcm_s16le"]
    args.append(str(dst))
    r = subprocess.run(args, capture_output=True, text=True, creationflags=_NO_WINDOW)
    if r.returncode:
        raise RuntimeError("ffmpeg: " + (r.stderr.strip()[-400:] or "lỗi không rõ"))
    return dst


def srt(spans, texts, speed=1.0):
    def ts(s):
        ms = int(round(s * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s_, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s_:02},{ms:03}"

    out = []
    for i, ((a, b), t) in enumerate(zip(spans, texts), 1):
        out.append(f"{i}\n{ts(a / speed)} --> {ts(b / speed)}\n{t.strip()}\n")
    return "\n".join(out)
