"""Tạo music video từ một file nhạc.

Ví dụ:
  python make_video.py song.mp3 --title "Tên bài hát" --lyrics loi.txt --lang vi --render
  python make_video.py song.mp3 --orientation landscape --subtitle-mode preview --theme "ocean, sunset"
  python make_video.py --render-only output/ten-bai/props.json      # render lại sau khi sửa props
"""
import os
import argparse
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

from musicvideo import audio, keywords, lyrics, scenes
from musicvideo.config import (CACHE_DIR, CLIPS_DIR, JOBS_PUBLIC_DIR, OUTPUT_DIR, PUBLIC_DIR,
                               REMOTION_DIR, SIZES, load_env)
from musicvideo.pixabay import Pixabay


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFD", name.lower()).replace("đ", "d")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "job"


def render(props_path: Path, out: Path) -> None:
    from musicvideo import render_tmp
    print(f"▶ Render bằng Remotion -> {out}")
    render_tmp.clean_leftovers(Path(os.environ.get("TEMP") or CACHE_DIR / "tmp"))
    # chỉ đưa file dự án này dùng (không chép cả kho clip vài GB vào thư mục tạm mỗi lần render)
    pub = render_tmp.minimal_public(PUBLIC_DIR, props_path.parent / "render-public",
                                    json.loads(props_path.read_text(encoding="utf-8")))
    base = f'npx remotion render src/index.ts MusicVideo "{out}" --props="{props_path}" --public-dir="{pub}" --timeout=120000'
    # Remotion đôi khi lỗi ngẫu nhiên 'No frame found at position' dù clip vẫn tốt
    # -> thử lại; lần sau giảm số luồng để bộ đọc frame ổn định hơn.
    attempts = [base, base + " --concurrency=2", base + " --concurrency=1"]
    for i, cmd in enumerate(attempts):
        r = subprocess.run(cmd, cwd=REMOTION_DIR, shell=True)
        if r.returncode == 0:
            shutil.rmtree(pub, ignore_errors=True)
            return
        if i < len(attempts) - 1:
            print(f"  ⚠ Render lỗi, thử lại lần {i + 2} (ít luồng hơn)…", flush=True)
    raise subprocess.CalledProcessError(r.returncode, cmd)


# bố cục: title_y (%), title_size (x cạnh ngắn), title_persist (hiện suốt video), show_title, sub_position (None = theo lựa chọn)
LAYOUTS = {
    "classic":       dict(show_title=True,  title_y=42, title_size=0.11,  title_persist=False, sub_position=None),
    "lyrics_center": dict(show_title=False, title_y=42, title_size=0.11,  title_persist=False, sub_position="center"),
    "intro_center":  dict(show_title=True,  title_y=42, title_size=0.11,  title_persist=False, sub_position="center"),
    "title_top":     dict(show_title=True,  title_y=12, title_size=0.075, title_persist=True,  sub_position="bottom"),
    "top_center":    dict(show_title=True,  title_y=12, title_size=0.075, title_persist=True,  sub_position="center"),
    "title_bottom":  dict(show_title=True,  title_y=86, title_size=0.06,  title_persist=True,  sub_position="center"),
    "lyrics_top":    dict(show_title=True,  title_y=82, title_size=0.075, title_persist=True,  sub_position="top"),
    "custom":        dict(show_title=True,  title_y=42, title_size=0.11,  title_persist=False, sub_position=None),  # tự chọn từng mục
}
TITLE_POS_Y = {"top": 12, "center": 42, "bottom": 84}
TITLE_SIZES = {"small": 0.06, "medium": 0.075, "large": 0.11}


def main() -> None:
    for stream in (sys.stdout, sys.stderr):  # console Windows mặc định cp1252 -> lỗi khi in tiếng Việt
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    load_env()
    import os

    p = argparse.ArgumentParser(description="AI Music Video Tool")
    p.add_argument("audio", nargs="?", help="file nhạc mp3/wav/m4a/flac")
    p.add_argument("--title", default="", help="tên bài hát hiện ở đầu video")
    p.add_argument("--subtitle-text", default="", help="dòng phụ dưới tên bài (ví dụ tên ca sĩ)")
    p.add_argument("--lyrics", help="file .txt lời bài hát (mỗi dòng một câu) — giúp phụ đề chính xác")
    p.add_argument("--lang", default=None, help="mã ngôn ngữ, ví dụ vi, en (bỏ trống = tự nhận)")
    p.add_argument("--whisper-model", default="small", help="tiny/base/small/medium/large-v3")
    p.add_argument("--no-auto-lyrics", action="store_true",
                   help="không tự tìm lời chuẩn trên mạng (LRCLIB / web) để sửa phụ đề")
    p.add_argument("--no-lyrics",action="store_true", help="bài không lời: bỏ qua phụ đề")
    p.add_argument("--orientation", choices=list(SIZES), default="portrait")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--scene-length", type=float, default=4.0, help="độ dài mong muốn mỗi cảnh (giây); 0 = auto, chỉ chuyển cảnh khi hát xong một câu")
    p.add_argument("--claude-model", default="", help="model Claude CLI, ví dụ claude-haiku-5-5, claude-sonnet-5-5, claude-opus-5-5, claude-fable-5-2")
    p.add_argument("--codex-model", default="", help="model Codex CLI (vd gpt-5.6-terra); trống = mặc định của gói")
    p.add_argument("--ai", default="", choices=["", "claude", "codex"], help="chỉ dùng CLI này (không dự phòng)")
    p.add_argument("--claude-effort", default="", choices=["", *keywords.EFFORTS], help="mức suy nghĩ của Claude")
    p.add_argument("--theme", help="chủ đề hình ảnh, ví dụ 'ocean, sunset, city night'")
    p.add_argument("--subtitle-mode", choices=["karaoke", "preview", "full", "glow", "mist", "p0"], default="karaoke")
    p.add_argument("--title-animation", default="zoom", help="hiệu ứng xuất hiện tên bài (id trong remotion/src/anim.ts)")
    p.add_argument("--title-out", default="fade", help="hiệu ứng biến mất tên bài")
    p.add_argument("--sub-in", default="", help="hiệu ứng xuất hiện mỗi câu phụ đề (trống = mặc định)")
    p.add_argument("--sub-out", default="fade", help="hiệu ứng biến mất mỗi câu phụ đề")
    p.add_argument("--title-color", default="#ffffff")
    p.add_argument("--title-font", default="Arial Black, Arial, sans-serif", help="phông tên bài")
    p.add_argument("--sub-font", default="Arial Black, Arial, sans-serif", help="phông phụ đề")
    p.add_argument("--sub-color", default="#ffffff", help="màu chữ phụ đề")
    p.add_argument("--sub-highlight", default="#ffd23f", help="màu tô karaoke")
    p.add_argument("--sub-stroke", default="#000000", help="màu viền phụ đề")
    p.add_argument("--sub-stroke-width", type=float, default=6, help="độ dày viền phụ đề")
    p.add_argument("--sub-size", type=float, default=6.5, help="cỡ chữ phụ đề, %% cạnh ngắn khung hình")
    p.add_argument("--sub-position", default="bottom", choices=["bottom", "center", "top"])
    p.add_argument("--layout", default="classic", choices=list(LAYOUTS),
                   help="bố cục tên bài / dòng phụ / phụ đề (classic = như cũ)")
    p.add_argument("--subtext-font", default="", help="phông dòng phụ (trống = giống phông tên bài)")
    p.add_argument("--title-pos", default="center", choices=["top", "center", "bottom", "hidden"], help="vị trí tên bài (layout custom)")
    p.add_argument("--title-show", default="intro", choices=["intro", "always"], help="tên bài hiện 4s đầu hay suốt video (layout custom)")
    p.add_argument("--title-size", default="large", choices=list(TITLE_SIZES), help="cỡ tên bài (layout custom)")
    p.add_argument("--sub-upper", action="store_true", help="viết hoa phụ đề")
    p.add_argument("--sub-lookahead", type=int, default=2, help="số chữ hiện trước (kiểu preview)")
    p.add_argument("--sub-in-dur", type=float, default=0.3, help="thời lượng hiệu ứng vào (s)")
    p.add_argument("--sub-out-dur", type=float, default=0.15, help="thời lượng hiệu ứng ra (s)")
    p.add_argument("--color-filter", default="none", help="bộ lọc màu phủ toàn video (id trong remotion/src/colorFilter.tsx, ví dụ natural, cinematic, kodak, bw)")
    p.add_argument("--filter-intensity", type=float, default=1.0, help="cường độ bộ lọc 0..1")
    p.add_argument("--render", action="store_true", help="render ra MP4 ngay sau khi chuẩn bị xong")
    p.add_argument("--render-only", metavar="PROPS", help="chỉ render lại từ một props.json đã có")
    p.add_argument("--job", help="tên thư mục job (mặc định lấy từ tên bài)")
    p.add_argument("--start", type=float, help="cắt nhạc: bắt đầu từ giây thứ…")
    p.add_argument("--end", type=float, help="cắt nhạc: kết thúc ở giây thứ…")
    p.add_argument("--fade-in", type=float, default=0.5, help="fade-in khi cắt (giây)")
    p.add_argument("--fade-out", type=float, default=1.5, help="fade-out khi cắt (giây)")
    p.add_argument("--logo", help="ảnh logo kênh (PNG nền trong suốt) hiện ở góc video")
    p.add_argument("--logo-position", default="top-right", choices=["top-right", "top-left", "bottom-right", "bottom-left"])
    p.add_argument("--logo-size", type=float, default=14, help="chiều rộng logo, %% cạnh ngắn khung hình")
    p.add_argument("--logo-opacity", type=float, default=0.9)
    a = p.parse_args()
    if a.codex_model:
        os.environ["MV_CODEX_MODEL"] = a.codex_model
    if a.ai:
        os.environ["MV_AI"] = a.ai

    if a.render_only:
        props = Path(a.render_only).resolve()
        render(props, props.parent / "video.mp4")
        return
    if not a.audio:
        p.error("cần đường dẫn file nhạc")

    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        sys.exit("Thiếu PIXABAY_API_KEY trong file .env (lấy tại https://pixabay.com/api/docs/)")

    src = Path(a.audio).resolve()
    job = a.job or slugify(a.title or src.stem)
    out_dir = OUTPUT_DIR / job
    pub_dir = JOBS_PUBLIC_DIR / job
    out_dir.mkdir(parents=True, exist_ok=True)
    pub_dir.mkdir(parents=True, exist_ok=True)

    print("① Chuẩn hóa audio")
    cut_file = out_dir / "song_cut.wav"
    if (a.start is not None or a.end is not None) and cut_file.exists() and cut_file.stat().st_size > 0:
        src = cut_file
        song = pub_dir / "song.wav"
    elif a.start is not None or a.end is not None:
        # cắt đoạn nhạc cần dùng (cho video short) — mọi bước sau chỉ xử lý đoạn này
        s, e = a.start or 0.0, a.end
        print(f"  cắt đoạn {s:.1f}s → {e:.1f}s" if e else f"  cắt từ {s:.1f}s đến hết")
        src = audio.cut(src, out_dir / "song_cut.wav", s, e, a.fade_in, a.fade_out)
        song = pub_dir / "song.wav"
    else:
        song = pub_dir / f"song{src.suffix.lower()}"
    if not (song.exists() and song.stat().st_size > 0):
        shutil.copyfile(src, song)
    wav = out_dir / "audio16k.wav"
    if wav.exists() and wav.stat().st_size > 0:
        print("  ↻ dùng lại audio đã chuẩn hóa")
    else:
        wav = audio.to_wav(src, wav)
    total = audio.duration_of(wav)
    print(f"  dài {total:.1f}s")

    lines: list[dict] = []
    lyr_file = out_dir / "lyrics.json"
    if not a.no_lyrics and lyr_file.exists():
        lines = json.loads(lyr_file.read_text(encoding="utf-8"))
        print(f"③ ↻ dùng lại lời đã nhận diện ({len(lines)} dòng)")
    elif not a.no_lyrics:
        asr_input = wav
        print(f"③ Nhận diện lời (Whisper {a.whisper_model}, CPU — có thể mất vài phút)")
        hint = lyrics.lyric_hint(Path(a.lyrics).read_text(encoding="utf-8")) if a.lyrics else ""
        if hint:
            print("  dùng lời bài hát bạn dán làm gợi ý từ vựng cho Whisper")
        recognized = lyrics.transcribe(asr_input, a.whisper_model, a.lang, hint)
        clipped = a.start is not None or a.end is not None
        lyrics.VARIANT_LOG.clear()
        # Luôn trích xuất phụ đề từ giọng hát trước (giữ chỗ ca sĩ ngắt nhịp), lời dán chỉ để đối chiếu sửa chữ
        if True:
            # Đã trích xuất xong -> tìm lời chuẩn (dán sẵn / LRCLIB / web) -> chỉ sửa chữ sai, giữ timing
            words = recognized
            ref = None
            if a.lyrics:
                ref = {"source": "lời bạn dán", "text": Path(a.lyrics).read_text(encoding="utf-8")}
            elif not a.no_auto_lyrics:
                print("  ③b Đối chiếu với lời bài hát chuẩn trên mạng")
                from musicvideo import lyrics_lookup
                heard = " ".join(w["text"] for line in recognized for w in line)
                ref = lyrics_lookup.find_reference(heard, a.title, a.subtitle_text, a.claude_model)
                if ref:
                    (out_dir / "lyrics_reference.txt").write_text(
                        f"# {ref['source']} (khớp {ref['score']:.0%})\n{ref['text']}", encoding="utf-8")
                else:
                    print("  ⚠ Không tìm được lời chuẩn khớp -> giữ phụ đề Whisper (có thể dán lời để sửa)")
            if ref:
                words, n = lyrics.correct_with_reference(recognized, ref["text"], audio=asr_input)
                print(f"  ✔ Sửa {n} chữ theo {ref['source']} (giữ nguyên thời gian karaoke)")
        if lyrics.VARIANT_LOG:
            print(f"  ✔ Giữ {len(lyrics.VARIANT_LOG)} chữ theo giọng hát thay vì lời dán "
                  f"(vd. ca sĩ hát 'anh' mà lời ghi 'em'): " + "; ".join(lyrics.VARIANT_LOG[:12]))
        lines = lyrics.to_lines(words)
        (out_dir / "lyrics.json").write_text(json.dumps(lines, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  {len(lines)} dòng lời")
        if not lines:
            print("  ⚠ Không nhận được lời. Hãy chọn đúng ngôn ngữ, dán lời bài hát, "
                  "hoặc bật tách giọng / dùng model Whisper lớn hơn.")

    print("④ Phân tích nhịp & chia cảnh")
    analysis = scenes.analyze(wav)
    scene_list = scenes.make_scenes(analysis, lines, a.scene_length)
    print(f"  tempo {analysis['tempo']:.0f} BPM, {len(scene_list)} cảnh")

    print("⑤ Chọn từ khóa hình ảnh")
    q_file = out_dir / "queries.json"
    queries = json.loads(q_file.read_text(encoding="utf-8")) if q_file.exists() else None
    if queries and len(queries) == len(scene_list):
        print("  ↻ dùng lại từ khóa đã chọn")
    else:
        queries = keywords.generate(scene_list, a.title, a.theme, a.claude_model, a.claude_effort)
        q_file.write_text(json.dumps(queries, ensure_ascii=False), encoding="utf-8")

    print("⑥ Tìm & tải clip từ Pixabay")
    px = Pixabay(key, CACHE_DIR, CLIPS_DIR, project_id=job)
    used: set[int] = set()
    portrait = a.orientation == "portrait"
    out_scenes = []
    for i, (sc, q) in enumerate(zip(scene_list, queries)):
        dur = sc["end"] - sc["start"]
        hit = px.find(q, dur + 1, portrait, used)
        clip_src, clip_dur, credit = "", dur, ""
        if hit:
            used.add(hit["id"])
            px.record_project(used)
            path = px.download(hit)
            clip_src = path.relative_to(PUBLIC_DIR).as_posix()
            clip_dur = float(hit.get("duration") or dur)
            credit = f'{hit.get("user", "")} — {hit.get("pageURL", "")}'
        print(f"  [{i + 1:>2}/{len(scene_list)}] {sc['start']:6.1f}s  '{q}'  -> {clip_src or 'KHÔNG TÌM THẤY'}")
        out_scenes.append({"src": clip_src, "start": sc["start"], "end": sc["end"], "clipDuration": clip_dur,
                           "query": q, "transition": sc["transition"], "credit": credit})

    w, h = SIZES[a.orientation]
    base = min(w, h)
    props = {
        "fps": a.fps, "width": w, "height": h, "duration": round(total, 3),
        "audio": song.relative_to(PUBLIC_DIR).as_posix(),
        "transitionSeconds": 0.8, "kenBurns": True, "darken": 0.25,
        "scenes": out_scenes,
        "lines": lines,
        "subtitle": {
            "mode": "preview" if a.subtitle_mode == "p0" else a.subtitle_mode,
            "lookahead": 0 if a.subtitle_mode == "p0" else a.sub_lookahead, "leadIn": 0.6,
            "fontFamily": a.sub_font, "fontSize": round(base * a.sub_size / 100),
            "color": a.sub_color, "highlightColor": a.sub_highlight, "strokeColor": a.sub_stroke, "strokeWidth": a.sub_stroke_width,
            "position": LAYOUTS[a.layout]["sub_position"] or a.sub_position, "uppercase": a.sub_upper,
            **({"animIn": a.sub_in} if a.sub_in else {}), "animOut": a.sub_out,
            "inDur": a.sub_in_dur, "outDur": a.sub_out_dur,
        },
        "title": {
            "enabled": bool(a.title) and LAYOUTS[a.layout]["show_title"] and not (a.layout == "custom" and a.title_pos == "hidden"), "text": a.title, "subtext": a.subtitle_text,
            "start": 0.3, "duration": max(4.0, total - 0.3) if (a.title_show == "always" if a.layout == "custom" else LAYOUTS[a.layout]["title_persist"]) else 4.0,
            "fontFamily": a.title_font, **({"subFontFamily": a.subtext_font} if a.subtext_font else {}), "fontSize": round(base * (TITLE_SIZES[a.title_size] if a.layout == "custom" else LAYOUTS[a.layout]["title_size"])),
            "color": a.title_color, "accentColor": "#ff4fa3", "animation": a.title_animation, "animOut": a.title_out, "y": TITLE_POS_Y.get(a.title_pos, 42) if a.layout == "custom" else LAYOUTS[a.layout]["title_y"],
        },
    }
    if a.logo and Path(a.logo).is_file():
        logo = pub_dir / f"logo{Path(a.logo).suffix.lower()}"
        if Path(a.logo).resolve() != logo.resolve():
            shutil.copyfile(a.logo, logo)
        props["logo"] = {"src": logo.relative_to(PUBLIC_DIR).as_posix(), "position": a.logo_position,
                         "size": max(3.0, min(50.0, a.logo_size)), "opacity": max(0.0, min(1.0, a.logo_opacity)),
                         "margin": 4}
    if a.color_filter and a.color_filter != "none":
        props["colorFilter"] = {"preset": a.color_filter, "intensity": max(0.0, min(1.0, a.filter_intensity))}
    props_path = out_dir / "props.json"
    props_path.write_text(json.dumps(props, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"✔ Đã tạo {props_path}")
    print(f"  Xem trước & chỉnh: cd remotion && npx remotion studio --props=\"{props_path}\"")

    if a.render:
        render(props_path, out_dir / "video.mp4")


if __name__ == "__main__":
    main()
