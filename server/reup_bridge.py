"""Reup Douyin -> timeline Studio chung.

Dự án Reup Douyin lưu phụ đề / lớp che theo THỜI GIAN VIDEO GỐC và track chính là các đoạn cắt của video gốc.
Ở đây đổi hết sang thời gian timeline (qua timeline_pieces) và sang các loại clip của Studio:
  đoạn video -> clip video (Video chính) · câu phụ đề -> khối chữ (track "Phụ đề") · giọng đọc -> clip âm thanh
  (track "Giọng đọc", gắn với khối chữ để bấm "Đọc lại" trong Studio) · lớp che -> clip "cover" · chữ, sticker, âm thanh.
File của dự án được hardlink sang thư mục public của Studio (không tốn thêm dung lượng).
"""
import os
import secrets
import shutil
from pathlib import Path

from apps.reup.backend import pipeline as RP
from apps.reup.backend.config import PROJECTS

TR_MAP = {"fade": "fade", "dissolve": "fade", "fadeblack": "fadeblack", "fadewhite": "fadewhite", "fadegrays": "fade",
          "wipeleft": "wipe-left", "wiperight": "wipe-right", "wipeup": "wipe-up", "wipedown": "wipe-down",
          "slideleft": "slide-left", "slideright": "slide-right", "slideup": "slide-up", "slidedown": "slide-down",
          "smoothleft": "soft-push", "smoothright": "soft-push", "smoothup": "slide-up", "smoothdown": "slide-down",
          "coverleft": "slide-left", "coverright": "slide-right", "revealleft": "wipe-left", "revealright": "wipe-right",
          "circleopen": "circle", "circleclose": "circle", "radial": "circle", "rectcrop": "split", "diagtl": "diag",
          "diagbr": "diag", "horzopen": "split", "vertopen": "split", "zoomin": "zoom-in", "pixelize": "glitch",
          "hblur": "blur", "squeezeh": "split", "squeezev": "split", "distance": "zoom-blur", "hlwind": "whip-left",
          "hrwind": "whip-right"}


def _uid():
    return secrets.token_hex(4)


def _link(src: Path, dst: Path):
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def to_timeline(pid: str, public_dir: Path, job_id: str) -> tuple[dict, str]:
    proj, d = RP.load(pid), PROJECTS / pid
    rel_root = f"jobs/{job_id}/reup"
    media, seen = [], {}

    def pub(rel: str, kind: str, name: str | None = None, dur=None):
        """file trong dự án RDY -> đường dẫn trong public của Studio (+ thêm vào Media một lần)."""
        if rel in seen:
            return seen[rel]
        f = d / rel
        if not f.is_file():
            return None
        src = f"{rel_root}/{rel.replace(os.sep, '/')}"
        _link(f, public_dir / src)
        seen[rel] = src
        if kind != "voice":
            media.append({"id": _uid(), "name": name or Path(rel).name, "src": src, "type": kind,
                          **({"duration": dur} if dur else {})})
        return src

    cv = proj["canvas"]
    W, H = int(cv["w"]) // 2 * 2, int(cv["h"]) // 2 * 2
    st = proj["style"]
    sets = proj.get("settings", {})
    tracks = [{"id": "tx", "kind": "mixed", "name": "Chữ"}, {"id": "ov", "kind": "mixed", "name": "Sticker"},
              {"id": "sub", "kind": "mixed", "name": "Phụ đề", **({"hidden": True} if proj.get("hide_subs") else {})},
              {"id": "cov", "kind": "mixed", "name": "Lớp che"},
              {"id": "v1", "kind": "main", "name": "Video chính"},
              {"id": "vo", "kind": "mixed", "name": "Giọng đọc"}, {"id": "fx", "kind": "mixed", "name": "Âm thanh"}]
    clips, notes = [], set()

    # ---- xoá chữ (inpaint): video gốc -> bản đã xoá chữ, dùng thay cho video gốc ----
    from apps.reup.backend import erase, media as RM
    clean = None
    if erase.erase_covers(proj["covers"]):
        fps = RM.probe(d / proj["source"]).get("fps") or 30
        clean = erase.cached(d, "clean", proj["source"], proj["covers"], fps, crf=16, duration=proj["video"]["duration"])

    def bake(c, j):
        """Đoạn có quay ngược / cắt khung / lật / xoay -> xuất sẵn thành file riêng (FFmpeg, giống lúc Reup Douyin xuất)."""
        src = clean if (clean and c.get("kind") == "source") else c["path"]
        out = f"fx_{j}_{secrets.token_hex(3)}.mp4"
        a, b = float(c["in"]), float(c["out"])
        rev = ",areverse" if c.get("reverse") else ""
        args = ["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", src, "-vf", "setpts=PTS-STARTPTS" + RP._look(c) + ",format=yuv420p"]
        if proj["video"].get("has_audio", True) and c.get("media") != "image":
            args += ["-af", f"asetpts=PTS-STARTPTS{rev}{RP._atempo(RP._spd(c))}"]
        RM.run([*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-c:a", "aac", "-b:a", "192k", out], cwd=d)
        return out

    def still(c, j):
        """Đóng băng: 1 khung hình tại điểm vào -> ảnh tĩnh."""
        src = clean if (clean and c.get("kind") == "source") else c["path"]
        out = f"freeze_{j}_{secrets.token_hex(3)}.png"
        vf = RP._look({**c, "speed": 1, "reverse": False, "freeze": False}).lstrip(",")
        RM.run(["-ss", f"{float(c['in']):.3f}", "-i", src, "-frames:v", "1", *(["-vf", vf] if vf else []), out], cwd=d)
        return out

    # ---- track chính ----
    t = 0.0
    prev = None
    fit = cv.get("fit", "blur")
    for c in proj.get("clips", []):
        L = RP._clip_len(c)
        if L <= 0.04:
            continue
        is_img = c.get("media") == "image"
        name = "Video gốc" if c.get("kind") == "source" else Path(c["path"]).stem
        path, baked = c["path"], False
        if c.get("kind") == "source" and clean:
            path = clean
        if c.get("freeze") and not is_img:
            path, is_img, baked = still(c, len(clips)), True, True
            name += " (đóng băng)"
        elif not is_img and (c.get("reverse") or c.get("crop") or c.get("flipH") or c.get("flipV") or c.get("rotate")):
            path, baked = bake(c, len(clips)), True
            name += " (quay ngược)" if c.get("reverse") else " (đã chỉnh khung)"
        src = pub(path, "image" if is_img else "video", name, None if is_img or baked else proj["video"]["duration"] if c.get("kind") == "source" else None)
        if not src:
            t += L
            continue
        vol = float(c.get("volume", 1)) * (float(sets.get("orig_volume", 1)) if c.get("kind") == "source" else 1)
        x = {"id": _uid(), "track": "v1", "type": "image" if is_img else "video", "src": src, "name": name,
             "start": round(t, 3), "dur": round(L, 3), "in": 0 if is_img or baked else float(c["in"]),
             "fit": "cover" if fit == "fill" else "contain", "volume": round(vol, 3)}
        if fit == "blur":
            x["bgBlur"] = 40
        if c.get("kind") == "source":      # phóng to / dịch khung của video gốc (Reup: canvas.zoom, ox, oy)
            if float(cv.get("zoom", 1) or 1) != 1:
                x["scale"] = round(float(cv["zoom"]), 4)
            if cv.get("ox") or cv.get("oy"):
                x["x"], x["y"] = round(50 + float(cv.get("ox") or 0) * 100, 2), round(50 + float(cv.get("oy") or 0) * 100, 2)
        if baked and not is_img:
            x["srcDur"] = round(L, 3)
        elif not is_img:
            x["srcDur"] = proj["video"]["duration"] if c.get("kind") == "source" else c.get("dur")
            if RP._spd(c) != 1:
                x["speed"] = RP._spd(c)
        tr = c.get("tr")
        if prev and tr and tr.get("type") in TR_MAP:
            x["transition"] = {"type": TR_MAP[tr["type"]], "dur": float(tr.get("dur", 0.5))}
        clips.append(x)
        prev = x
        t += L

    # ---- phụ đề + giọng đọc (theo thời gian gốc -> các mảnh trên timeline) ----
    vvol = float(sets.get("voice_volume", 1))
    for s in proj.get("segments", []):
        text = RP.tts.strip_tags(s.get("dst") or "")
        for i, (a, b) in enumerate(RP.timeline_pieces(proj, float(s["start"]), float(s["end"]))):
            if b - a < 0.05:
                continue
            tid = _uid()
            if text:
                clips.append({"id": tid, "track": "sub", "type": "text", "start": round(a, 3), "dur": round(b - a, 3), "name": text,
                              "reup": {"seg": s["id"], "speaker": s.get("speaker"), "src": s.get("src", ""), "emotion": s.get("emotion")},
                              "title": {"enabled": True, "text": s.get("dst", ""), "subtext": "", "start": 0, "duration": round(b - a, 3),
                                        "fontFamily": f"{st.get('font', 'Arial')}, sans-serif", "fontSize": round(st["size"] * H),
                                        "color": st.get("color", "#ffffff"), "strokeColor": st.get("outline", "#000000"),
                                        "strokeWidth": round(st.get("outline_w", 0.0025) * H, 1), "bold": bool(st.get("bold", True)),
                                        "shadow": st.get("shadow", 0) > 0, "x": round(st.get("x", 0.5) * 100, 2),
                                        "y": round(st.get("y", 0.8) * 100, 2), "animIn": "none", "animOut": "none",
                                        "animation": "none", "inDur": 0.1, "outDur": 0.1,
                                        **({"bgColor": st.get("bg_color", "#000000"), "bgOpacity": st.get("bg_op", 0.6)} if st.get("bg") == "box" else {})}})
            if i == 0 and s.get("audio") and not s.get("mute"):
                src = pub(s["audio"], "voice")
                if src:
                    ad = float(s.get("audio_dur") or (b - a))
                    v = RP.voice_of(proj, s)
                    aid = _uid()
                    clips.append({"id": aid, "track": "vo", "type": "audio", "src": src, "name": "🔊 " + text[:40],
                                  "start": round(a, 3), "dur": round(ad, 3), "in": 0, "srcDur": ad,
                                  "volume": round(vvol * float(s.get("volume", 1)), 3),
                                  "tts": {"voice": v, "emotion": s.get("emotion", "neutral"), "rate": 0, "of": tid if text else None}})
                    if text:
                        clips[-2]["ttsId"] = aid

    # ---- lớp che (thời gian gốc): toạ độ theo khung video gốc -> đổi sang khung xuất (vừa/phủ khung, phóng, dịch) ----
    W0, H0 = float(proj["video"]["width"]), float(proj["video"]["height"])
    k = (max if fit == "fill" else min)(W / W0, H / H0) * float(cv.get("zoom", 1) or 1)
    vl = (W - W0 * k) / 2 + float(cv.get("ox") or 0) * W
    vt = (H - H0 * k) / 2 + float(cv.get("oy") or 0) * H
    for c in proj.get("covers", []):
        if c.get("mode") == "erase":
            continue   # đã xoá chữ thẳng trên video (bản clean)
        for a, b in RP.timeline_pieces(proj, float(c["start"]), float(c["end"])):
            clips.append({"id": _uid(), "track": "cov", "type": "cover", "name": "Lớp che", "start": round(a, 3), "dur": round(b - a, 3),
                          "x": round((vl + (c["x"] + c["w"] / 2) * W0 * k) / W * 100, 2),
                          "y": round((vt + (c["y"] + c["h"] / 2) * H0 * k) / H * 100, 2),
                          "w": round(c["w"] * W0 * k / W * 100, 2), "h": round(c["h"] * H0 * k / H * 100, 2),
                          "blur": max(2, round(float(c.get("blur", 0.012)) * H)), "darken": c.get("darken", 0.15),
                          "feather": c.get("feather", 0.3)})

    # ---- chữ tự nhập (thời gian timeline) ----
    for x in proj.get("texts", []):
        clips.append({"id": _uid(), "track": "tx", "type": "text", "start": x["start"], "dur": round(x["end"] - x["start"], 3),
                      "name": (x.get("text") or "Chữ").split("\n")[0],
                      "title": {"enabled": True, "text": x.get("text", ""), "subtext": "", "start": 0, "duration": round(x["end"] - x["start"], 3),
                                "fontFamily": f"{x.get('font', 'Arial')}, sans-serif", "fontSize": round(float(x.get("size", 0.08)) * H),
                                "color": x.get("color", "#ffffff"), "bold": bool(x.get("bold")), "italic": bool(x.get("italic")),
                                "x": round(x.get("x", 0.5) * 100, 2), "y": round(x.get("y", 0.15) * 100, 2),
                                "animIn": "pop" if x.get("anim") == "pop" else "fade", "animOut": "fade",
                                **({"bgColor": x.get("bg", "#000000"), "bgOpacity": x.get("bg_op", 0.6)} if x.get("bg_on") else {})}})

    # ---- sticker / ảnh phủ: góc trên-trái + rộng (tỉ lệ khung) -> tâm + phóng ----
    for o in proj.get("overlays", []):
        src = pub(o["path"], "image", Path(o["path"]).stem)
        if not src:
            continue
        ar = 1.0
        try:
            from PIL import Image
            with Image.open(d / o["path"]) as im:
                ar = im.width / im.height
        except Exception:
            pass
        ow = float(o.get("w", 0.3)) * W
        oh = ow / ar
        clips.append({"id": _uid(), "track": "ov", "type": "image", "src": src, "name": Path(o["path"]).stem,
                      "start": o["start"], "dur": round(o["end"] - o["start"], 3), "fit": "contain",
                      "x": round((o.get("x", 0.35) * W + ow / 2) / W * 100, 2), "y": round((o.get("y", 0.1) * H + oh / 2) / H * 100, 2),
                      "scale": round(ow / min(W, H * ar), 4), "opacity": o.get("opacity", 1)})

    # ---- âm thanh hiệu ứng / nhạc ----
    for s in proj.get("sfx", []):
        src = pub(s["path"], "audio", Path(s["path"]).stem)
        if src:
            L = round(float(s["end"]) - float(s["start"]), 3)
            clips.append({"id": _uid(), "track": "fx", "type": "audio", "src": src, "name": Path(s["path"]).stem,
                          "start": s["start"], "dur": L, "in": float(s.get("in", 0)), "volume": float(s.get("volume", 1))})

    used = {c["track"] for c in clips}
    tracks = [x for x in tracks if x["id"] in used or x["kind"] == "main"]
    tl = {"version": 1, "fps": 30, "width": W, "height": H, "background": "#000000",
          "tracks": tracks, "clips": clips, "media": media,
          "reup": {"pid": pid, "mode": proj.get("mode"), "title": proj.get("name", ""),
                   "speakers": [{k: sp.get(k) for k in ("id", "name", "voice", "color", "rate")} for sp in proj.get("speakers", [])]}}
    return tl, " ".join(sorted(notes))
