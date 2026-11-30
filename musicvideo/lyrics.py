"""Lấy lời bài hát kèm thời điểm từng chữ.

- Không có lời sẵn: Whisper (faster-whisper) tự nghe.
- Có file lời (.txt, mỗi dòng một câu): vẫn chạy Whisper để lấy thời gian, rồi căn lời
  của người dùng vào kết quả nhận diện (chính xác hơn nhiều so với để Whisper tự đoán chữ).
"""
import difflib
import re
import unicodedata
from pathlib import Path

Word = dict  # {"text": str, "start": float, "end": float}


def lyric_hint(lyric_text: str, limit: int = 600) -> str:
    """Đầu lời bài hát làm 'gợi ý' cho Whisper: nghe đúng từ vựng, chính tả, dấu thanh của bài hơn."""
    lines = [l.strip() for l in lyric_text.splitlines() if l.strip() and not l.strip().startswith(("[", "("))]
    text = " ".join(lines)
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0]


def transcribe(audio: Path, model_size: str = "small", language: str | None = None,
               hint: str = "") -> list[list[Word]]:
    from faster_whisper import WhisperModel

    import soundfile as sf

    # Đọc WAV 16kHz mono (đã chuẩn hóa bằng FFmpeg) và đưa thẳng mảng mẫu cho Whisper,
    # tránh phụ thuộc vào bộ giải mã PyAV (các bản mới không tương thích).
    samples, sr = sf.read(str(audio), dtype="float32", always_2d=False)
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    if sr != 16000:
        raise ValueError(f"cần audio 16kHz, nhận {sr}Hz")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    lines, lang = _run(model, samples, 0.0, language, True, hint)
    print(f"  ngôn ngữ nhận diện: {lang}")

    # Whisper hay "đứt mạch" giữa bài (condition_on_previous_text kẹt lại) và bỏ sót cả đoạn lời.
    # Nghe lại riêng từng khoảng trống dài (kể cả đoạn cuối) với ngữ cảnh mới.
    total = len(samples) / sr
    for g0, g1 in _gaps(lines, total, GAP_RETRY):
        extra, _ = _run(model, samples[int(g0 * sr):int(g1 * sr)], g0, lang, False, hint)
        extra = [l for l in extra if l[0]["start"] >= g0 - 0.2 and l[-1]["end"] <= g1 + 0.5]
        if extra:
            print(f"  nghe lại {g0:.1f}s→{g1:.1f}s: thêm {len(extra)} dòng")
            lines.extend(extra)
    lines.sort(key=lambda l: l[0]["start"])
    return lines


GAP_RETRY = 6.0  # khoảng không có lời dài hơn mức này thì nghe lại


def _gaps(lines: list[list[Word]], total: float, min_gap: float) -> list[tuple[float, float]]:
    out, prev = [], 0.0
    for l in lines + [[{"start": total, "end": total}]]:
        if l[0]["start"] - prev >= min_gap:
            out.append((prev, l[0]["start"]))
        prev = max(prev, l[-1]["end"])
    return out


def _run(model, samples, offset: float, language, cond: bool, hint: str = ""):
    # KHÔNG dùng VAD: bộ lọc giọng nói coi giọng hát lẫn trong nhạc là tiếng ồn và cắt mất lời.
    segments, info = model.transcribe(
        samples, language=language, word_timestamps=True, vad_filter=False, beam_size=5,
        # Giữ ngữ cảnh câu trước: với nhạc, tắt đi lại khiến Whisper "bịa" câu kiểu "subscribe…"
        condition_on_previous_text=cond,
        initial_prompt=hint or None,
    )
    lines = []
    for seg in segments:
        # Không lọc theo no_speech_prob: với giọng hát lẫn nhạc, chỉ số này luôn cao (0.8–0.97)
        # kể cả khi là lời thật -> lọc sẽ xoá nhầm lời. Chỉ bỏ các câu "ảo giác" quen thuộc.
        if HALLUCINATION.search(seg.text):
            continue
        ws = [w for w in (seg.words or []) if w.word.strip()]
        if _ghost(ws):
            continue
        words = [
            # chữ ngân dài quá mức (thường do Whisper gộp cả khoảng nhạc trước đó) -> chỉ giữ phần cuối
            {"text": w.word.strip(),
             "start": round(max(float(w.start), float(w.end) - LONG_WORD) + offset, 3),
             "end": round(float(w.end) + offset, 3)}
            for w in ws
        ]
        words = _drop_vocalise(words)
        if words:
            lines.extend(split_line(words))
    return lines, info.language


# Câu Whisper hay "bịa" ra ở đoạn chỉ có nhạc (học từ phụ đề YouTube)
HALLUCINATION = re.compile(r"subscribe|đăng ký kênh|ghiền mì gõ|cảm ơn các bạn đã (xem|theo dõi)|"
                           r"like và share|amara\.org|vietsub|thanks for watching", re.I)


LONG_WORD = 4.0  # giây

# Tiếng ngân / ngâm nga không lời Whisper ghi thành chữ ("Ả Ả Ả Ả…", "ơ ơ ơ", "la la la")
VOCALISE = re.compile(r"^(a+|ả+|á+|à+|ạ+|ơ+|ờ+|ở+|o+|ô+|ồ+|u+|ư+|ừ+|ah+|oh+|uh+|hm+|mm+|la+|na+|ha+|hu+|yeah)[.,!?…~-]*$", re.I)


def _drop_vocalise(words: list[Word], min_run: int = 3) -> list[Word]:
    """Bỏ chuỗi >= min_run tiếng ngân liền nhau (1–2 tiếng như "oh" trong lời thật thì giữ),
    và bỏ cả đoạn nếu nó chỉ toàn tiếng ngân ("A A")."""
    if all(VOCALISE.match(w["text"].strip()) for w in words):
        return []
    out, i = [], 0
    while i < len(words):
        j = i
        while j < len(words) and VOCALISE.match(words[j]["text"].strip()):
            j += 1
        if j - i >= min_run:
            i = j
            continue
        out.extend(words[i:max(j, i + 1)])
        i = max(j, i + 1)
    return out


def _ghost(ws) -> bool:
    """Đoạn Whisper 'bịa' ở phần chỉ có nhạc (nhạc dạo cuối/giữa bài): nó lặp lại lời gợi ý / câu trước
    với độ tin cậy từng chữ gần 0, hoặc dồn nhiều chữ vào cùng một thời điểm (chữ dài 0 giây).
    Lời hát thật dù lẫn nhạc vẫn có độ tin cậy trung bình ~0.7–0.85."""
    if not ws:
        return True
    prob = sum(float(w.probability) for w in ws) / len(ws)
    if prob < 0.3:
        return True
    if any(float(w.end) - float(w.start) > LONG_WORD for w in ws) and prob < 0.6:  # chữ "kéo" qua cả đoạn nhạc
        return True
    zero = sum(float(w.end) - float(w.start) < 0.02 for w in ws)
    return len(ws) >= 3 and zero >= len(ws) / 2


def split_line(words: list[Word], max_words: int = 8, gap: float = 0.6) -> list[list[Word]]:
    """Chặt đoạn dài thành dòng phụ đề ngắn: ngắt ở dấu câu, chỗ ngừng hát, hoặc khi quá dài."""
    out, cur = [], []
    for i, w in enumerate(words):
        if cur and (w["start"] - cur[-1]["end"] > gap or len(cur) >= max_words
                    or (_starts_sentence(w, cur[-1]) and len(cur) >= 2)):
            out.append(cur)
            cur = []
        cur.append(w)
        if w["text"][-1:] in ",.!?;" and len(cur) >= 3:
            out.append(cur)
            cur = []
    if cur:
        if out and len(cur) <= 2 and len(out[-1]) + len(cur) <= max_words + 2 and not _starts_sentence(cur[0], out[-1][-1]):
            out[-1].extend(cur)  # tránh dòng mồ côi 1–2 chữ (trừ khi đó là đầu câu sau)
        else:
            out.append(cur)
    return out


def _starts_sentence(w: Word, prev: Word | None) -> bool:
    """Whisper viết hoa chữ đầu câu: chữ hoa giữa dòng (không sau dấu câu) = câu hát mới bắt đầu."""
    t = w["text"].strip()
    if not t or not t[0].isupper() or t.isupper() and len(t) > 1:  # "OK", "TV"... không tính
        return False
    return prev is None or prev["text"][-1:] not in ",;:-"


def _norm(token: str) -> str:
    """Chữ thường, bỏ dấu và ký tự đặc biệt để so khớp ('Yêu,' -> 'yeu')."""
    token = unicodedata.normalize("NFD", token.lower()).replace("đ", "d")
    return "".join(c for c in token if unicodedata.category(c)[0] in "LN")


# Cặp chữ hay khác nhau giữa bản lời và giọng hát thật (ca sĩ nam/nữ, hát lại đổi ngôi).
# Khi Whisper nghe rõ một chữ trong cặp mà lời dán ghi chữ kia -> giữ chữ ca sĩ hát.
_VARIANTS = [{"anh", "em"}, {"chang", "nang"}, {"chong", "vo"}, {"ong", "ba"}, {"trai", "gai"},
             {"co", "cau"}, {"chau", "co"}, {"he", "she"}, {"him", "her"}, {"his", "her"}, {"boy", "girl"},
             {"man", "woman"}, {"king", "queen"}, {"husband", "wife"}, {"boyfriend", "girlfriend"}]
VARIANT_LOG: list[str] = []  # các chỗ đã giữ theo giọng hát (để in ra log)


def _variant(heard: str, ref: str) -> bool:
    a, b = _norm(heard), _norm(ref)
    return a != b and {a, b} in _VARIANTS


def _keep_sung(heard: dict, ref_tok: str) -> str:
    """Chữ hiển thị: giữ chữ ca sĩ hát nếu là biến thể (anh/em…), giữ hoa/thường và dấu câu của lời dán."""
    if not _variant(heard["text"], ref_tok):
        return ref_tok
    core = re.sub(r"[^\w]", "", heard["text"])
    if ref_tok[:1].isupper():
        core = core[:1].upper() + core[1:]
    VARIANT_LOG.append(f"{ref_tok} -> {core} ({heard['start']:.1f}s)")
    return re.sub(r"\w+", core, ref_tok, count=1)


def align_lyrics(lyric_text: str, recognized: list[list[Word]], total: float) -> list[list[Word]]:
    lyric_lines = [l.strip() for l in lyric_text.splitlines() if l.strip() and not l.strip().startswith("[")]
    user = [(li, tok) for li, line in enumerate(lyric_lines) for tok in line.split()]
    rec = [w for line in recognized for w in line]
    if not user:
        return recognized

    times: list[tuple[float, float] | None] = [None] * len(user)
    sm = difflib.SequenceMatcher(None, [_norm(t) for _, t in user], [_norm(w["text"]) for w in rec], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = (rec[j1 + k]["start"], rec[j1 + k]["end"])
        elif tag == "replace" and i2 - i1 == j2 - j1:
            # cùng số chữ: giữ thời gian từng chữ; chữ biến thể (anh/em…) lấy theo giọng hát
            for k in range(i2 - i1):
                w = rec[j1 + k]
                times[i1 + k] = (w["start"], w["end"])
                li, tok = user[i1 + k]
                user[i1 + k] = (li, _keep_sung(w, tok))
        elif tag == "replace":
            # Whisper nghe sai chữ: chia đều khoảng thời gian của đoạn nghe sai cho các chữ đúng
            a, b = rec[j1]["start"], rec[j2 - 1]["end"]
            step = (b - a) / (i2 - i1)
            for k in range(i2 - i1):
                times[i1 + k] = (a + k * step, a + (k + 1) * step)

    # Chữ không khớp được: nội suy giữa hai chữ đã biết thời gian
    i = 0
    while i < len(times):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(times) and times[j] is None:
            j += 1
        left = times[i - 1][1] if i > 0 else (rec[0]["start"] if rec else 0.0)
        right = times[j][0] if j < len(times) else total
        right = min(right, left + 0.6 * (j - i))  # chữ không khớp: tối đa ~0.6s mỗi chữ
        start = i
        if right - left < 0.15 * (j - i) and i > 0:
            # không còn chỗ trống: chia chung thời lượng với chữ đứng trước
            start, left = i - 1, times[i - 1][0]
        step = max(right - left, 0.1) / (j - start)
        for k in range(start, j):
            times[k] = (left + (k - start) * step, left + (k - start + 1) * step)
        i = j

    lines: list[list[Word]] = [[] for _ in lyric_lines]
    for (li, tok), (s, e) in zip(user, times):
        lines[li].append({"text": tok, "start": round(s, 3), "end": round(max(e, s + 0.05), 3)})
    return [l for l in lines if l]


def _ref_lines(ref_text: str) -> list[list[str]]:
    lines = [l.strip() for l in ref_text.splitlines() if l.strip() and not l.strip().startswith(("[", "(", "#"))]
    return [[t for t in l.split() if _norm(t)] for l in lines]


def _ref_tokens(ref_text: str) -> list[str]:
    return [t for l in _ref_lines(ref_text) for t in l]


def match_score(heard: str, ref_text: str) -> float:
    """Tỉ lệ chữ Whisper nghe được có mặt (đúng thứ tự) trong lời chuẩn — để chọn đúng bài."""
    a = [_norm(t) for t in heard.split() if _norm(t)]
    b = [_norm(t) for t in _ref_tokens(ref_text)]
    if not a or not b:
        return 0.0
    hit = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return hit / len(a)


def _anchored_opcodes(blocks, n_a: int, n_b: int) -> list[tuple]:
    """Opcode như SequenceMatcher, nhưng bỏ các cụm khớp ngắn (1–2 chữ) nhảy xa trong lời chuẩn —
    thường là chữ trùng ngẫu nhiên ở chỗ khác của bài (vd. 'buồn' ở một câu khác)."""
    kept, pa, pb = [], 0, 0
    for a, b, size in blocks:
        if not size:
            continue
        if size >= 3 or not kept or (b - pb) <= (a - pa) + 3:
            kept.append((a, b, size))
            pa, pb = a + size, b + size
    ops, pa, pb = [], 0, 0
    for a, b, size in [*kept, (n_a, n_b, 0)]:
        if pa < a or pb < b:
            tag = "replace" if pa < a and pb < b else ("delete" if pa < a else "insert")
            ops.append((tag, pa, a, pb, b))
        if size:
            ops.append(("equal", a, a + size, b, b + size))
        pa, pb = a + size, b + size
    return ops


def correct_with_reference(recognized: list[list[Word]], ref_text: str,
                           max_fix: int = 6, rebreak: bool = True, audio: Path | None = None) -> tuple[list[list[Word]], int]:
    """Sửa chữ Whisper nghe sai bằng lời chuẩn, GIỮ NGUYÊN thời gian từng chữ và cách chia dòng.

    - Chữ khớp (bỏ dấu): lấy chữ của lời chuẩn (sửa dấu thanh), giữ start/end.
    - Đoạn nghe sai nằm GIỮA hai đoạn khớp: thay bằng chữ đúng; cùng số chữ -> giữ nguyên từng
      start/end, khác số chữ -> chia đều khoảng thời gian đoạn đó.
    - Đoạn ở mép (đầu/cuối clip) hoặc quá dài: không tự sửa (có thể là phần lời ngoài đoạn cắt).
    Trả về (dòng đã sửa, số chữ đã thay đổi).
    """
    rec = [dict(w, line=li) for li, line in enumerate(recognized) for w in line]
    ref_lines = _ref_lines(ref_text)
    ref = [t for l in ref_lines for t in l]
    ref_li = [i for i, l in enumerate(ref_lines) for _ in l]  # chữ thứ k của lời chuẩn thuộc câu nào
    if not rec or not ref:
        return recognized, 0
    ref_n = [_norm(t) for t in ref]
    changed = 0

    def fix(span: list[dict], depth: int = 0) -> list[dict]:
        nonlocal changed
        sm = difflib.SequenceMatcher(None, [_norm(w["text"]) for w in span], ref_n, autojunk=False)
        blocks = [b for b in sm.get_matching_blocks() if b.size]
        if depth:
            # Căn lại một đoạn lệch (vd. đoạn rap khác bản lời dán): cụm trùng 1–2 chữ đứng lẻ loi giữa
            # một vùng dài không khớp không phải neo thật -> bỏ, kẻo chèn nhầm lời dán vào chỗ khác.
            # Cụm ngắn nằm sát các cụm trùng khác (điệp khúc hát lại, nghe sai vài chữ) thì vẫn giữ.
            ok = [b.size >= 3 for b in blocks]  # neo chắc; cụm ngắn chỉ được nhận khi nối liền tới neo chắc
            changed_ok = True
            while changed_ok:
                changed_ok = False
                for i, b in enumerate(blocks):
                    if ok[i]:
                        continue
                    if (i and ok[i - 1] and b.a - (blocks[i - 1].a + blocks[i - 1].size) <= 4) or \
                       (i + 1 < len(blocks) and ok[i + 1] and blocks[i + 1].a - (b.a + b.size) <= 4):
                        ok[i] = changed_ok = True
            blocks = [b for b, k in zip(blocks, ok) if k]
        ops = _anchored_opcodes([*blocks, (len(span), len(ref_n), 0)], len(span), len(ref_n))
        out: list[dict] = []
        for k, (tag, j1, j2, i1, i2) in enumerate(ops):
            part = span[j1:j2]
            if tag == "equal":
                for x, (w, t) in enumerate(zip(part, ref[i1:i2])):
                    if t != w["text"]:
                        changed += 1
                    out.append(dict(w, text=t, ref=i1 + x))
                continue
            bounded = 0 < k < len(ops) - 1 and ops[k - 1][0] == "equal" and ops[k + 1][0] == "equal"
            n_rec, n_ref = j2 - j1, i2 - i1
            small = max(n_rec, n_ref) <= max_fix and (min(n_rec, n_ref) == 0 or max(n_rec, n_ref) <= 2 * min(n_rec, n_ref))
            # Cụm vắt qua một quãng không hát (nhạc dạo): chia đều thời gian sẽ tạo dòng phụ đề dài hàng chục giây
            if any(part[x + 1]["start"] - part[x]["end"] > 2.0 for x in range(len(part) - 1)):
                small = False
            if bounded and small and tag == "replace":
                a, b = part[0]["start"], part[-1]["end"]
                for x, t in enumerate(ref[i1:i2]):
                    if n_rec == n_ref:
                        s, e, li = part[x]["start"], part[x]["end"], part[x]["line"]
                        t = _keep_sung(part[x], t)
                        if t == part[x]["text"]:
                            changed -= 1  # giữ nguyên chữ ca sĩ hát -> không tính là sửa
                    else:
                        step = (b - a) / n_ref
                        s, e = a + x * step, a + (x + 1) * step
                        li = part[min(int(x * n_rec / n_ref), n_rec - 1)]["line"]
                    out.append({"text": t, "start": round(s, 3), "end": round(e, 3), "line": li, "ref": i1 + x})
                changed += max(n_rec, n_ref)
            elif bounded and small and tag == "insert" and out:
                # Whisper bỏ sót chữ: chia thời lượng chữ đứng trước cho nó và các chữ bị sót
                prev = out.pop()
                words = [prev["text"], *ref[i1:i2]]
                step = (prev["end"] - prev["start"]) / len(words)
                for x, t in enumerate(words):
                    out.append({"text": t, "start": round(prev["start"] + x * step, 3),
                                "end": round(prev["start"] + (x + 1) * step, 3), "line": prev["line"],
                                "ref": prev.get("ref") if x == 0 else i1 + x - 1})
                changed += n_ref
            elif bounded and small and tag == "delete":
                changed += n_rec  # Whisper nghe thừa chữ (lặp/ảo giác) -> bỏ
            elif tag == "replace" and 0 < n_rec <= 4 and (
                    (k == len(ops) - 1 and k > 0 and ops[k - 1][0] == "equal"
                     and part[0]["start"] - span[j1 - 1]["end"] <= 2.0) or
                    (k == 0 and len(ops) > 1 and ops[1][0] == "equal"
                     and span[j2]["start"] - part[-1]["end"] <= 2.0)):
                # (chỉ khi cụm nằm sát đoạn khớp: cách xa vài giây thường là câu hát lặp lại, không phải phần nối)
                # Mép đầu/cuối clip, cạnh một đoạn khớp: lấy đúng n_rec chữ liền kề trong lời chuẩn, thay 1-1
                s0 = i1 if k > 0 else max(i2 - n_rec, i1)
                seg = ref[s0:s0 + n_rec] if k > 0 else ref[s0:i2]
                for x, (w, t) in enumerate(zip(part, seg)):
                    out.append(dict(w, text=_keep_sung(w, t), ref=s0 + x))
                out.extend(part[len(seg):])
                changed += len(seg)
            elif n_rec >= 4 and depth < 4 and tag in ("replace", "delete"):
                # Đoạn dài không khớp (vd. điệp khúc hát lại): căn riêng đoạn đó với toàn bộ lời chuẩn
                out.extend(fix(part, depth + 1))
            else:
                out.extend(part)  # không chắc -> giữ nguyên chữ Whisper
        return out

    fixed = fix(rec)
    if rebreak and sum(w.get("ref") is not None for w in fixed) >= len(fixed) * 0.6:
        return _break_by_reference(fixed, ref_li, vocal_envelope(audio) if audio else None), changed
    lines: list[list[Word]] = [[] for _ in recognized]
    for w in fixed:
        li = w.pop("line")
        w.pop("ref", None)
        lines[li].append(w)
    return [l for l in lines if l], changed


ENV_HOP = 0.05  # giây / điểm của đường độ lớn giọng hát


def vocal_envelope(audio: Path):
    """Độ lớn dải tần giọng hát (250–3500 Hz) mỗi 50ms — để tìm chỗ ca sĩ ngừng/ngắt nhịp."""
    try:
        import numpy as np
        import soundfile as sf
        x, sr = sf.read(str(audio), dtype="float32", always_2d=False)
        if x.ndim > 1:
            x = x.mean(axis=1)
        X = np.fft.rfft(x)
        f = np.fft.rfftfreq(len(x), 1 / sr)
        X[(f < 250) | (f > 3500)] = 0
        v = np.fft.irfft(X, len(x))
        h = int(sr * ENV_HOP)
        return np.sqrt(np.convolve(v ** 2, np.ones(h) / h, "same"))[::h]
    except Exception as e:  # thiếu thư viện / file lỗi -> chỉ chia theo câu của lời
        print(f"  (không đo được chỗ ngắt nhịp: {e})")
        return None


def _split_at_pauses(p: list[dict], env, min_words: int = 8, min_part: int = 3,
                     min_quiet: float = 0.8) -> list[list[dict]]:
    """Câu dài: nếu giữa câu có quãng lặng giọng hát (ca sĩ ngắt nhịp) thì tách tại chữ gần đầu quãng lặng."""
    if env is None or len(p) < min_words:
        return [p]
    import numpy as np
    a, b = int(p[0]["start"] / ENV_HOP), int(p[-1]["end"] / ENV_HOP)
    seg = env[a:b]
    if len(seg) < 10:
        return [p]
    quiet = seg < 0.7 * float(np.median(seg))
    best, i = None, 0
    while i < len(quiet):  # quãng lặng dài nhất, không tính sát đầu/cuối câu
        if quiet[i]:
            j = i
            while j < len(quiet) and quiet[j]:
                j += 1
            t0, t1 = (a + i) * ENV_HOP, (a + j) * ENV_HOP
            if (t1 - t0 >= min_quiet and t0 > p[0]["start"] + 0.3 and t1 < p[-1]["end"] - 0.3
                    and (best is None or t1 - t0 > best[1] - best[0])):
                best = (t0, t1)
            i = j
        else:
            i += 1
    if not best:
        return [p]
    # tách sau chữ cuối cùng kết thúc trước (hoặc ngay đầu) quãng lặng
    ks = [k for k in range(min_part, len(p) - min_part + 1) if p[k - 1]["end"] <= best[0] + 0.1]
    k = max(ks) if ks else None
    if k is None:
        return [p]
    return _split_at_pauses(p[:k], env) + _split_at_pauses(p[k:], env)


def _break_by_reference(words: list[dict], ref_li: list[int], env=None, max_words: int = 12,
                        pause: float = 2.5) -> list[list[Word]]:
    """Chia dòng phụ đề: không bao giờ vắt một câu của lời chuẩn sang câu khác; trong một câu thì ngắt
    tại chỗ ca sĩ ngừng hát (đo trên audio) như cách ca sĩ ngắt nhịp. Chữ không gắn được với lời chuẩn
    đi theo dòng đang chạy. Câu vẫn quá dài thì chặt đôi."""
    groups: list[list[dict]] = []
    cur_li = None
    for w in words:
        r = w.pop("ref", None)
        w.pop("line", None)
        li = ref_li[r] if r is not None else cur_li
        prev = groups[-1][-1] if groups and groups[-1] else None
        if r is None and prev is not None and _starts_sentence(w, prev):
            # chữ không khớp lời chuẩn nhưng là đầu câu mới (Whisper viết hoa) -> đừng nối vào đuôi câu trước
            groups.append([])
            li = cur_li = None
        elif groups and cur_li is None and r is not None and w["start"] - prev["end"] < 0.6:
            pass  # câu vừa mở bằng chữ không khớp (vd. "Một") -> chữ khớp hát liền sau thuộc cùng câu
        elif not groups or (li is not None and li != cur_li):
            groups.append([])
        groups[-1].append(w)
        if li is not None:
            cur_li = li
    out: list[list[Word]] = []
    for g in groups:
        parts, cur = [], [g[0]]
        for w in g[1:]:
            if w["start"] - cur[-1]["end"] > pause:
                parts.append(cur)
                cur = []
            cur.append(w)
        parts.append(cur)
        for p in [q for part in parts for q in _split_at_pauses(part, env)]:
            n = -(-len(p) // max_words)  # số dòng cần để mỗi dòng <= max_words
            size = -(-len(p) // n)
            out.extend(p[i:i + size] for i in range(0, len(p), size))
    return out


def to_lines(words_by_line: list[list[Word]]) -> list[dict]:
    """Định dạng mà Remotion dùng: [{start, end, words:[...]}]."""
    return [{"start": ws[0]["start"], "end": ws[-1]["end"], "words": ws} for ws in words_by_line if ws]
