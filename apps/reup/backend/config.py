from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS = ROOT / "projects"
FRONTEND = ROOT / "frontend"
PROJECTS.mkdir(exist_ok=True)

# ---- 3 chế độ ngôn ngữ duy nhất của app ----
MODES = {
    "zh-vi": {"label": "Trung → Việt", "src": "zh", "dst": "vi", "asr_model": "small",
              "asr_prompt": "以下是普通话的对话，请使用简体中文和标点符号。",
              "src_name": "tiếng Trung", "dst_name": "tiếng Việt"},
    "en-vi": {"label": "Anh → Việt", "src": "en", "dst": "vi", "asr_model": "small",
              "asr_prompt": None, "src_name": "tiếng Anh", "dst_name": "tiếng Việt"},
    "vi-en": {"label": "Việt → Anh", "src": "vi", "dst": "en", "asr_model": "medium",  # tiếng Việt cần model lớn hơn
              "asr_prompt": "Sau đây là đoạn hội thoại tiếng Việt, có dấu câu đầy đủ.",
              "src_name": "tiếng Việt", "dst_name": "tiếng Anh"},
}
DEFAULT_MODE = "zh-vi"

# Độ tăng tốc tối đa khi giọng đọc dài hơn khoảng thời gian câu gốc
MAX_TEMPO = 1.3

# Giọng Edge (cần mạng). VieNeu (25 giọng Việt, offline) được nạp ở backend/voices.py
EDGE_VOICES = [
    {"id": "edge:vi-VN-HoaiMyNeural", "name": "HoaiMy – Nữ (Edge, cần mạng)", "gender": "female", "lang": "vi"},
    {"id": "edge:vi-VN-NamMinhNeural", "name": "NamMinh – Nam (Edge, cần mạng)", "gender": "male", "lang": "vi"},
] + [
    {"id": f"edge:{v}", "name": f"{v.split('-')[2].replace('Neural', '')} – {g} · {v[3:5]} (Edge)",
     "gender": "female" if g == "Nữ" else "male", "lang": "en"}
    for v, g in [
        ("en-US-AndrewNeural", "Nam"), ("en-US-BrianNeural", "Nam"), ("en-US-GuyNeural", "Nam"),
        ("en-US-ChristopherNeural", "Nam"), ("en-US-EricNeural", "Nam"), ("en-GB-RyanNeural", "Nam"),
        ("en-AU-WilliamNeural", "Nam"),
        ("en-US-AvaNeural", "Nữ"), ("en-US-EmmaNeural", "Nữ"), ("en-US-JennyNeural", "Nữ"),
        ("en-US-AriaNeural", "Nữ"), ("en-US-MichelleNeural", "Nữ"), ("en-GB-SoniaNeural", "Nữ"),
        ("en-AU-NatashaNeural", "Nữ"),
    ]
]
for _v in EDGE_VOICES:
    _v["engine"] = "edge"

# Giọng mặc định khi app tự gán nhân vật, theo ngôn ngữ đích
DEFAULT_VOICE = {
    "vi": {"male": "vieneu:Hải Đăng", "female": "vieneu:Trúc Ly"},
    "en": {"male": "edge:en-US-AndrewNeural", "female": "edge:en-US-AvaNeural"},
}
VOICES = []  # được điền bởi voices.load()

SPEAKER_COLORS = ["#4f8cff", "#ff5c8a", "#3ecf8e", "#f5a524", "#a66cff"]
