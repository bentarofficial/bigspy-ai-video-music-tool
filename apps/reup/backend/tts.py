"""Giọng đọc tiếng Việt. Kiến trúc plugin: mỗi engine là 1 hàm synth(text, voice, out_path, emotion, rate).

- vieneu:  VieNeu-TTS v3 Turbo (offline, CPU, 25 giọng, Apache-2.0) – mặc định
- edge:    edge-tts (cần mạng) – dự phòng

Thẻ cảm xúc trong câu: [cười], [thở dài], [hắng giọng] – VieNeu đọc ra âm thanh tương ứng,
phụ đề sẽ tự ẩn các thẻ này. Edge không hiểu thẻ nên sẽ bỏ đi.
"""
import asyncio
import re
import threading

TAG_RE = re.compile(r"\[[^\]]*\]\s*")

# Điều chỉnh nhẹ theo cảm xúc (tốc độ %, cao độ Hz)
EMOTION_PROSODY = {
    "neutral": (0, 0), "happy": (6, 15), "sad": (-10, -15), "angry": (10, 10),
    "fear": (8, 20), "surprise": (5, 25), "whisper": (-8, -10),
}


def strip_tags(text):
    return TAG_RE.sub("", text).strip()


# ---------------- edge-tts ----------------
def _edge(text, voice, out_path, emotion="neutral", rate=0):
    import edge_tts
    r, p = EMOTION_PROSODY.get(emotion, (0, 0))
    r += rate

    async def go():
        c = edge_tts.Communicate(strip_tags(text), voice, rate=f"{r:+d}%", pitch=f"{p:+d}Hz")
        await c.save(str(out_path))
    asyncio.run(go())


# ---------------- VieNeu-TTS ----------------
_vn, _vn_lock = None, threading.Lock()


def vieneu_model():
    global _vn
    with _vn_lock:
        if _vn is None:
            from vieneu import Vieneu
            _vn = Vieneu()  # v3 Turbo, ONNX/CPU (fp32 – CPU đời cũ không hỗ trợ int8 VNNI)
    return _vn


def vieneu_voices():
    """[(id, tên hiển thị, giới tính)] – không cần tải model (đọc danh sách tĩnh của SDK nếu có)."""
    try:
        voices = vieneu_model().list_preset_voices()
    except Exception:
        return []
    out = []
    for label, vid in voices:
        parts = [p.strip() for p in label.replace("⭐", "").split("—")[-1].split("·")]
        gender = "female" if parts and parts[0].lower().startswith("nữ") else "male"
        star = "⭐ " if "⭐" in label else ""
        out.append((vid, f"{star}{vid} – {' · '.join(parts)}", gender))
    return out


def _vieneu(text, voice, out_path, emotion="neutral", rate=0):
    from . import media
    tts = vieneu_model()
    with _vn_lock:  # ONNX trên CPU: chạy từng câu một
        audio = tts.infer(text, voice=voice)
        tts.save(audio, str(out_path))
    r = EMOTION_PROSODY.get(emotion, (0, 0))[0] + rate
    if r:
        tmp = str(out_path) + ".tmp.wav"
        media.to_wav(out_path, tmp, tempo=max(0.6, 1 + r / 100), sr=48000)
        import os
        os.replace(tmp, out_path)


ENGINES = {"edge": _edge, "vieneu": _vieneu}
EXT = {"edge": "mp3", "vieneu": "wav"}


def synth(text, voice_id, out_path, emotion="neutral", rate=0, tries=7):
    import time
    engine, _, voice = voice_id.partition(":")
    for i in range(tries):  # dịch vụ online đôi khi trả lỗi ngẫu nhiên -> thử lại
        try:
            return ENGINES[engine](text, voice, out_path, emotion, rate)
        except Exception:
            if i == tries - 1 or engine != "edge":
                raise
            time.sleep(2 * (i + 1))
