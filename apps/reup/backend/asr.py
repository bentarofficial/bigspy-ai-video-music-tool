"""Nhận dạng giọng nói -> các câu có timestamp CHÍNH XÁC (faster-whisper, chạy CPU).

Whisper chỉ cho thời gian câu rất thô (câu sau bắt đầu ngay khi câu trước hết, kể cả lúc im lặng),
làm phụ đề / giọng đọc hiện TRƯỚC khi nhân vật nói. Vì vậy:
  1. Lấy thời gian theo TỪNG CHỮ (word_timestamps): câu bắt đầu ở chữ đầu, kết thúc ở chữ cuối.
  2. Tách câu khi giữa câu có quãng lặng dài (>= GAP_SPLIT giây).
  3. Tinh chỉnh theo năng lượng âm thanh thật: dời điểm đầu tới lúc tiếng nói cất lên, cắt im lặng ở cuối.
Chế độ Trung/Anh dùng model "small"; tiếng Việt dùng "medium" (tải ~1.5GB lần đầu).
"""
import time
import wave

import numpy as np

GAP_SPLIT = 0.8      # giây im lặng giữa 2 chữ thì tách thành 2 câu
SR = 16000
HOP = 320            # khung 20ms

_models = {}


def _get_model(name):
    if name not in _models:
        from faster_whisper import WhisperModel
        for attempt in range(5):  # mạng tới HuggingFace hay bị ngắt -> thử lại
            try:
                _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
                break
            except Exception:
                if attempt == 4:
                    raise
                time.sleep(3)
    return _models[name]


def _energy(audio):
    n = len(audio) // HOP
    frames = audio[:n * HOP].reshape(n, HOP)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    floor = np.percentile(rms, 20)
    thr = max(floor * 3.0, np.percentile(rms, 60) * 0.35, 0.004)
    return rms, thr


def _refine(start, end, rms, thr):
    """Dời đầu câu tới tiếng nói thật (tối đa 1s), cắt đuôi im lặng (tối đa 1s)."""
    i, j = int(start * SR / HOP), int(end * SR / HOP)
    j = min(j, len(rms) - 1)
    lim = min(i + 50, j - 10)                       # 50 khung = 1s, giữ câu dài >= 0.2s
    while i < lim and rms[i] < thr:
        i += 1
    lim = max(j - 50, i + 10)
    while j > lim and rms[j] < thr:
        j -= 1
    return round(i * HOP / SR, 2), round((j + 1) * HOP / SR, 2)


def transcribe(wav_path, lang="zh", model_name="small", initial_prompt=None, progress=None, duration=0):
    model = _get_model(model_name)
    # Tự đọc WAV 16kHz mono (tránh lỗi tương thích thư viện 'av')
    with wave.open(str(wav_path)) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    rms, thr = _energy(audio)
    out = _run(model, audio, lang, initial_prompt, progress, duration)
    # Whisper đôi khi "ảo giác" lặp lại nguyên câu nhắc (hay gặp với video ngắn / câu rời) -> chạy lại không câu nhắc
    if initial_prompt and _echoes_prompt(out, initial_prompt):
        out = _run(model, audio, lang, None, progress, duration)
    # tinh chỉnh theo năng lượng + không để câu chồng nhau
    for k, seg in enumerate(out):
        a, b = _refine(seg["start"], seg["end"], rms, thr)
        nxt = out[k + 1]["start"] if k + 1 < len(out) else 1e9
        # phụ đề hiện tối thiểu 0.8s (nếu chưa tới câu sau) để kịp đọc
        seg["start"], seg["end"] = a, round(min(max(b, a + 0.8), nxt - 0.02), 2)
    return [s for s in out if s["end"] > s["start"]]


def _norm(t):
    return "".join(ch for ch in t.lower() if ch.isalnum())


def _echoes_prompt(out, prompt):
    """Có câu nào chỉ là một phần của câu nhắc (vd '请使用简体中文和标点符号')?"""
    p = _norm(prompt)
    return any(len(_norm(s["src"])) >= 4 and _norm(s["src"]) in p for s in out)


def _run(model, audio, lang, initial_prompt, progress, duration):
    segments, _info = model.transcribe(
        audio, language=lang, vad_filter=True, beam_size=5, initial_prompt=initial_prompt,
        word_timestamps=True, vad_parameters={"min_silence_duration_ms": 300},
    )
    out = []
    for s in segments:
        words = [w for w in (s.words or []) if w.word.strip()]
        if not words:
            if s.text.strip():
                out.append({"start": s.start, "end": s.end, "src": s.text.strip()})
            continue
        # gom chữ thành câu, tách tại quãng lặng dài
        groups, cur = [], [words[0]]
        for prev, w in zip(words, words[1:]):
            if w.start - prev.end >= GAP_SPLIT:
                groups.append(cur)
                cur = []
            cur.append(w)
        groups.append(cur)
        for g in groups:
            text = "".join(w.word for w in g).strip()
            if text:
                out.append({"start": g[0].start, "end": g[-1].end, "src": text})
        if progress and duration:
            progress(min(s.end / duration, 1.0))
    return out
