"""Dịch phụ đề bằng Claude CLI (claude -p) của gói đang đăng nhập trên máy.
3 chế độ: Trung → Việt, Anh → Việt, Việt → Anh. Mỗi chế độ có quy tắc riêng."""
import json
import re
import shutil
import subprocess

CHUNK = 80  # số câu mỗi lần gửi

TO_VI = """Bạn là biên dịch viên Vietsub chuyên nghiệp cho video ngắn / phim ngắn.
Dịch các câu thoại {src_name} dưới đây sang tiếng Việt.

Yêu cầu:
- Dịch theo NGỮ CẢNH cả đoạn hội thoại, văn nói tự nhiên như người Việt nói chuyện.
- "speaker" là giới tính người nói do máy đoán (có thể sai). Nếu nội dung cho thấy rõ người nói khác giới, hãy tin nội dung.
- Xưng hô đúng quan hệ nhân vật (anh/em, mẹ/con, sếp/cậu...), nhất quán xuyên suốt.
- Giữ cảm xúc: dùng từ cảm thán và dấu câu (!, ?!, ...) phù hợp.
- Có thể chèn thẻ âm thanh [cười], [thở dài], [hắng giọng] vào "text" CHỈ khi nhân vật thật sự cười/thở dài
  trong cảnh (dùng tiết chế, tối đa 1 thẻ/câu). Thẻ này để giọng đọc phát ra tiếng, không hiện trên phụ đề.
- NGẮN GỌN: mỗi câu phải đọc được trong khoảng "sec" giây (≈ 4 âm tiết/giây).
{extra}- Không gộp, không bỏ câu. Giữ nguyên "id".
- Với mỗi câu, đoán thêm "emotion" (một trong: neutral, happy, sad, angry, fear, surprise, whisper).
- Trả thêm "speaker": giới tính người nói theo bạn đánh giá ("male" hoặc "female").
{context}
Chỉ trả về JSON array, không giải thích: [{{"id": ..., "speaker": "male|female", "text": "...", "emotion": "..."}}]

Dữ liệu:
{data}
"""

EXTRA = {
    "zh": "- Tên riêng: dùng Hán Việt, nhất quán.\n",
    "en": "- Tiếng lóng / meme tiếng Anh: chuyển sang cách nói tương đương tự nhiên của người Việt. Tên người giữ nguyên.\n",
}

TO_EN = """You are a professional subtitle translator for short-form video (TikTok / Reels / YouTube Shorts).
Translate the Vietnamese dialogue lines below into natural spoken English.

Rules:
- Translate in CONTEXT of the whole conversation; sound like native speakers talking, Netflix-subtitle quality.
- Vietnamese pronouns (anh/em, chị/em, mẹ/con, tao/mày...) carry relationship and tone: render that tone
  through word choice (warm, rude, respectful), not literal "older brother". Keep it consistent.
- "speaker" is the machine-guessed gender (may be wrong); trust the content if it clearly says otherwise.
- Keep emotion with interjections and punctuation (!, ?!, ...).
- You MAY add a sound tag [laugh] or [sigh] only when the character really laughs/sighs (max 1 per line).
- SHORT: each line must be speakable within "sec" seconds (≈ 2.5 words per second).
- Keep Vietnamese personal names as-is (without diacritics is fine).
- Never merge or drop lines. Keep "id".
- Also return "emotion" (one of: neutral, happy, sad, angry, fear, surprise, whisper)
  and "speaker" ("male" or "female") by your judgement.
{context}
Return ONLY a JSON array, no explanation: [{{"id": ..., "speaker": "male|female", "text": "...", "emotion": "..."}}]

Data:
{data}
"""


def _claude():
    exe = shutil.which("claude") or shutil.which("claude.cmd")
    if not exe:
        raise RuntimeError("Không tìm thấy Claude CLI (lệnh 'claude'). Hãy cài và đăng nhập Claude Code.")
    return exe


def _ask(prompt):
    p = subprocess.run([_claude(), "-p", "--output-format", "json"], input=prompt,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=600, creationflags=0x08000000)
    if p.returncode != 0:
        raise RuntimeError("Claude CLI lỗi: " + (p.stderr or p.stdout)[-800:])
    try:
        result = json.loads(p.stdout).get("result", "")
    except json.JSONDecodeError:
        result = p.stdout
    m = re.search(r"\[.*\]", result, re.S)
    if not m:
        raise RuntimeError("Claude không trả về JSON hợp lệ: " + result[:300])
    return json.loads(m.group(0))


def translate_segments(segments, mode_cfg, progress=None, title=""):
    """segments: list có id, src, start, end. Ghi 'dst', 'emotion', có thể sửa 'speaker'."""
    to_en = mode_cfg["dst"] == "en"
    summary = ""
    for i in range(0, len(segments), CHUNK):
        part = segments[i:i + CHUNK]
        data = json.dumps([{"id": s["id"], "speaker": s.get("speaker"), "text": s["src"],
                            "sec": round(s["end"] - s["start"], 1)} for s in part], ensure_ascii=False)
        if to_en:
            ctx = (f"\nVideo title / hashtags (topic context, use it to pick the right meaning of ambiguous words): {title}\n" if title else "") + \
                  (f"\nPreviously translated lines (for continuity):\n{summary}\n" if summary else "")
            prompt = TO_EN.format(context=ctx, data=data)
        else:
            ctx = (f"\nTiêu đề / hashtag của video (ngữ cảnh chủ đề, dùng để hiểu đúng từ nhiều nghĩa): {title}\n" if title else "") + \
                  (f"\nĐoạn trước đã dịch (để giữ mạch, xưng hô):\n{summary}\n" if summary else "")
            prompt = TO_VI.format(src_name=mode_cfg["src_name"], extra=EXTRA.get(mode_cfg["src"], ""),
                                  context=ctx, data=data)
        res = {str(r["id"]): r for r in _ask(prompt)}
        for s in part:
            r = res.get(str(s["id"]))
            if r:
                s["dst"] = (r.get("text") or r.get("vi") or "").strip()
                s["emotion"] = r.get("emotion", "neutral")
                g = str(r.get("speaker", "")).strip().lower()
                g = {"nam": "male", "nữ": "female"}.get(g, g)
                if g in ("male", "female") and s.get("speaker") in ("male", "female"):
                    s["speaker"] = g
        summary = "\n".join(s.get("dst", "") for s in part[-15:])
        if progress:
            progress(min((i + CHUNK) / len(segments), 1.0))
    return segments


ONSCREEN_VI = """Bạn làm Vietsub cho video ngắn (Douyin/TikTok). Trên hình có các dòng chữ {src_name}
(tiêu đề, chú thích, chữ trang trí, bảng hiệu...). Hãy viết lại mỗi dòng bằng tiếng Việt để đè lên đúng chỗ đó.

Yêu cầu QUAN TRỌNG NHẤT: người Việt xem lướt phải hiểu ngay ý, đọc thấy tự nhiên như dân mạng Việt viết caption.
- Dịch Ý, không dịch từng chữ. Tuyệt đối không văn sách vở, không Hán Việt khó hiểu
  (vd "油盐不进" -> "nói kiểu gì cũng không nghe", không phải "dầu muối không vào").
- Thành ngữ, chơi chữ, meme, tiếng lóng Trung: đổi sang cách nói tương đương của người Việt;
  nếu không có thì nói thẳng ý nghĩa.
- Tiêu đề / câu giật tít: viết kiểu caption TikTok Việt, ngắn, có hồn.
- Giữ xưng hô và ngữ cảnh theo lời thoại bên dưới (ai nói với ai, quan hệ gì).
- NGẮN: dài tối đa khoảng {ratio} lần số chữ gốc ("len"), vì phải vừa đúng khung chữ cũ.
- Tên riêng: Hán Việt quen thuộc hoặc giữ nguyên nếu là tên thương hiệu.
- Nếu dòng chỉ là chữ vô nghĩa / logo / watermark (vd "抖音", ID tài khoản) thì trả "text": "".
Giữ nguyên "id". Chỉ trả về JSON array: [{{"id": ..., "text": "..."}}]
{context}
Dữ liệu:
{data}
"""

ONSCREEN_EN = """You localize on-screen text of a short video (TikTok/Reels). The frame shows these {src_name} text
lines (titles, captions, signs...). Rewrite each one in natural English to overlay on the same spot.
- Translate the MEANING, casual and instantly understandable, like a native TikTok caption. Never stiff or literal.
- Idioms / slang / wordplay: use the English equivalent, or just say what it means.
- SHORT: at most about {ratio}x the original length ("len"), it must fit the old text box.
- If a line is only a logo / watermark / account ID, return "text": "".
Keep "id". Return ONLY a JSON array: [{{"id": ..., "text": "..."}}]
{context}
Data:
{data}
"""


def translate_onscreen(items, segments, mode_cfg, title=""):
    """items: [{text, start, end}] chữ trên hình -> ghi item['dst']."""
    to_en = mode_cfg["dst"] == "en"
    talk = "\n".join(f"[{s['start']:.0f}s] {s.get('src', '')} => {s.get('dst', '')}" for s in segments[:120])
    ctx = (f"\nTiêu đề / hashtag video: {title}\n" if title else "") + \
          (f"\nLời thoại trong video (gốc => đã dịch), để hiểu ngữ cảnh:\n{talk}\n" if talk else "")
    for i in range(0, len(items), CHUNK):
        part = items[i:i + CHUNK]
        data = json.dumps([{"id": i + k, "text": t["text"], "len": len(t["text"]), "at": f"{t['start']:.0f}s"}
                           for k, t in enumerate(part)], ensure_ascii=False)
        tpl = ONSCREEN_EN if to_en else ONSCREEN_VI
        ratio = 1.6 if mode_cfg["src"] != "zh" else 3
        res = {str(r["id"]): r for r in _ask(tpl.format(src_name=mode_cfg["src_name"], ratio=ratio, context=ctx, data=data))}
        for k, t in enumerate(part):
            r = res.get(str(i + k))
            t["dst"] = (r.get("text") or "").strip() if r else ""
    return items
