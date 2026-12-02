"""Danh sách giọng đọc: VieNeu (tiếng Việt, offline) + Edge (Việt dự phòng, Anh)."""
from . import config, tts


def load():
    vn = [{"id": f"vieneu:{vid}", "name": name, "gender": g, "engine": "vieneu", "lang": "vi"}
          for vid, name, g in tts.vieneu_voices()]
    config.VOICES[:] = vn + config.EDGE_VOICES
    if not vn:  # chưa có VieNeu -> giọng Việt mặc định về Edge
        config.DEFAULT_VOICE["vi"] = {"male": "edge:vi-VN-NamMinhNeural", "female": "edge:vi-VN-HoaiMyNeural"}
    return config.VOICES


def default_for(gender, lang="vi"):
    v = config.DEFAULT_VOICE.get(lang, {}).get(gender)
    if v:
        return v
    same = [x for x in config.VOICES if x["lang"] == lang]
    return (same or config.VOICES)[0]["id"]
