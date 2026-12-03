"""Xuất nhanh bằng FFmpeg cho timeline "thường" (cắt ghép video/ảnh, âm thanh, chữ tĩnh / mờ dần, lớp che mờ).

Remotion phải mở Chrome chụp từng khung -> chậm. Ở đây FFmpeg ghép thẳng; chữ vẫn do Remotion vẽ nhưng chỉ
1 ảnh PNG trong suốt cho mỗi khối chữ (composition TextSheet) -> giống hệt bản xem trước.
Timeline có hiệu ứng đặc biệt (karaoke, chuyển cảnh, hiệu ứng chữ, Ken Burns, chỉnh màu…) -> eligible() trả lý do,
nơi gọi dùng Remotion như cũ.
"""
import json
import math
import os
import subprocess
from pathlib import Path

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from apps.reup.backend.media import FFMPEG, NOWIN, probe  # noqa: E402

SIMPLE_ANIM = {None, "", "none", "fade"}
AFMT = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"


def eligible(tl: dict) -> str | None:
    """None = xuất nhanh được; ngược lại là lý do phải dùng Remotion."""
    if (tl.get("filter") or {}).get("preset", "none") not in ("none", None) or any(
            (tl.get("filter") or {}).get(k) for k in ("brightness", "contrast", "saturation", "temperature", "tint", "hue", "fade", "vignette")):
        return "bộ lọc màu"
    hidden = {t["id"] for t in tl["tracks"] if t.get("hidden")}
    for c in tl["clips"]:
        if c.get("track") in hidden and c.get("type") != "audio":
            continue
        t = c.get("type")
        if t == "lyrics":
            return "phụ đề karaoke"
        if (c.get("transition") or {}).get("type") not in (None, "none"):
            return "chuyển cảnh"
        if t in ("video", "image"):
            if c.get("kenBurns") or c.get("adjust") or float(c.get("rotation") or 0):
                return "Ken Burns / chỉnh màu / xoay"
        if t == "text":
            ti = c.get("title") or {}
            if (ti.get("animIn", ti.get("animation", "fade")) not in SIMPLE_ANIM or ti.get("animOut", "fade") not in SIMPLE_ANIM
                    or float(c.get("rotation") or 0)):
                return "hiệu ứng chữ"
        if t == "cover" and c.get("mode") != "erase" and float(c.get("opacity", 1)) < 1:
            return "lớp che trong suốt"
    return None


def qsv_enc(opts: dict) -> list | None:
    """Tham số mã hoá Intel Quick Sync tương ứng x264 (None = máy không có / chọn "Nén tốt")."""
    enc = opts.get("enc") or []
    if os.environ.get("NO_HW_ENCODE") or "-crf" not in enc or enc[enc.index("-preset") + 1] == "medium":
        return None
    try:
        ok = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.2", "-c:v", "h264_qsv", "-f", "null", "-"],
                            capture_output=True, timeout=20, creationflags=NOWIN).returncode == 0
    except Exception:  # noqa: BLE001
        ok = False
    q = int(enc[enc.index("-crf") + 1]) + 1     # global_quality ~ crf + 1 cho cùng độ nét
    return ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", str(q), "-look_ahead", "0"] if ok else None


def cut(tl: dict, a: float, b: float) -> dict:
    """Chỉ xuất một đoạn [a, b] (giây): giữ các clip chạm đoạn, cắt đầu/đuôi, dời về 0."""
    out = []
    for c in tl["clips"]:
        s, e = float(c["start"]), float(c["start"]) + float(c["dur"])
        if e <= a + 1e-3 or s >= b - 1e-3:
            continue
        head, tail = max(a - s, 0.0), max(e - b, 0.0)
        c = {**c, "start": round(max(s, a) - a, 4), "dur": round(min(e, b) - max(s, a), 4)}
        if head:
            if c["type"] in ("video", "audio"):
                c["in"] = float(c.get("in") or 0) + head * float(c.get("speed") or 1)
            c["fadeIn"] = max(float(c.get("fadeIn") or 0) - head, 0)
        if tail:
            c["fadeOut"] = max(float(c.get("fadeOut") or 0) - tail, 0)
        if c.get("title"):
            ti = {**c["title"], "duration": c["dur"]}
            if head:
                ti["inDur"] = max(float(ti.get("inDur", 0.5)) - head, 0)
            if tail:
                ti["outDur"] = max(float(ti.get("outDur", 0.5)) - tail, 0)
            c["title"] = ti
        out.append(c)
    return {**tl, "clips": out, "_len": round(b - a, 4)}


def _fit_size(c, vw, vh, W, H):
    a = vw / max(vh, 1)
    contain = (c.get("fit") or "cover") == "contain"
    dw, dh = (W, W / a) if (a > W / H) == contain else (H * a, H)
    s = float(c.get("scale") or 1)
    return max(2, round(dw * s / 2) * 2), max(2, round(dh * s / 2) * 2)


def _mask(path: Path, w: int, h: int, core: tuple, f: float):
    """Mặt nạ lớp che (giống CoverClip của Studio): lõi (x, y, w, h) đặc, ra ngoài lõi mờ dần trong f px."""
    from PIL import Image
    import numpy as np
    x, y, bw, bh = core
    f = max(f, 0.001)
    dx = np.maximum(np.maximum(x - (np.arange(w) + 0.5), (np.arange(w) + 0.5) - (x + bw)), 0)
    dy = np.maximum(np.maximum(y - (np.arange(h) + 0.5), (np.arange(h) + 0.5) - (y + bh)), 0)
    m = np.clip(1 - np.maximum.outer(dy, dx) / f, 0, 1)
    Image.fromarray((m * 255).astype("uint8"), "L").save(path)


def _src_hash(remotion_dir: Path) -> str:
    """Mã của mã nguồn Remotion (đổi code vẽ chữ -> đóng gói & ảnh đệm cũ tự hết hiệu lực)."""
    import hashlib
    h = hashlib.sha1()
    for f in sorted((remotion_dir / "src").rglob("*")):
        if f.is_file():
            h.update(str(f.relative_to(remotion_dir)).encode()); h.update(f.read_bytes())
    return h.hexdigest()[:12]


def _text_bundle(remotion_dir: Path, key: str, log) -> Path:
    """Đóng gói Remotion 1 lần (public rỗng – vẽ chữ không cần file media), dùng lại cho mọi lần xuất sau."""
    root = remotion_dir / ".text_cache"
    b = root / f"bundle_{key}"
    if (b / "index.html").exists():
        return b
    import shutil
    for old in root.glob("bundle_*"):
        shutil.rmtree(old, ignore_errors=True)
    empty = root / "empty_public"
    empty.mkdir(parents=True, exist_ok=True)
    tmp = root / f"tmp_{key}"
    shutil.rmtree(tmp, ignore_errors=True)
    p = subprocess.run(f'npx remotion bundle src/index.ts --out-dir="{tmp}" --public-dir="{empty}" --log=error',
                       cwd=remotion_dir, shell=True, stdout=log, stderr=subprocess.STDOUT, creationflags=NOWIN)
    if p.returncode != 0 or not (tmp / "index.html").exists():
        raise RuntimeError("Đóng gói Remotion lỗi")
    tmp.rename(b)
    return b


def text_stills(tl: dict, texts: list, work: Path, remotion_dir: Path, public: Path, log) -> list:
    """Mỗi khối chữ -> PNG trong suốt đã cắt về vùng có chữ + vị trí (x, y).
    Ảnh được nhớ theo nội dung khối chữ: xuất lại mà chữ không đổi thì không phải chạy Remotion."""
    if not texts:
        return []
    import hashlib
    import shutil
    from PIL import Image
    key = _src_hash(remotion_dir)
    cache = remotion_dir / ".text_cache" / "png"
    cache.mkdir(parents=True, exist_ok=True)

    def ck(c):      # vị trí trên timeline / id / track không ảnh hưởng hình chữ
        d = {k: v for k, v in c.items() if k not in ("start", "id", "track")}
        raw = json.dumps([key, tl["width"], tl["height"], d], ensure_ascii=False, sort_keys=True)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]

    keys = [ck(c) for c in texts]
    meta = lambda k: cache / f"{k}.json"
    miss = list(dict.fromkeys(k for k in keys if not meta(k).exists()))
    if miss:
        todo = [texts[keys.index(k)] for k in miss]
        out = work / "texts"
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True, exist_ok=True)
        props = work / "texts.props.json"
        props.write_text(json.dumps({"width": tl["width"], "height": tl["height"], "clips": todo}, ensure_ascii=False), encoding="utf-8")
        bundle = _text_bundle(remotion_dir, key, log)
        cmd = (f'npx remotion render "{bundle}" TextSheet "{out}" --sequence --image-format=png --props="{props}" '
               f'--log=error')
        p = subprocess.run(cmd, cwd=remotion_dir, shell=True, stdout=log, stderr=subprocess.STDOUT, creationflags=NOWIN)
        files = sorted(out.glob("*.png"), key=lambda f: int("".join(ch for ch in f.stem if ch.isdigit()) or 0))
        if p.returncode != 0 or len(files) != len(todo):
            raise RuntimeError("Vẽ chữ lỗi (Remotion TextSheet)")
        for k, f in zip(miss, files):     # cắt về vùng có chữ -> đè ảnh nhỏ thay vì cả khung hình
            im = Image.open(f)
            bb = im.getchannel("A").getbbox() or (0, 0, 2, 2)
            x0, y0 = bb[0] // 2 * 2, bb[1] // 2 * 2
            x1, y1 = min(-(-bb[2] // 2) * 2, im.width), min(-(-bb[3] // 2) * 2, im.height)
            im.crop((x0, y0, max(x1, x0 + 2), max(y1, y0 + 2))).save(cache / f"{k}.png")
            meta(k).write_text(json.dumps([x0, y0]), encoding="utf-8")
    print(f"[fast] ảnh chữ: {len(texts)} khối, vẽ mới {len(miss)}", flush=True)
    return [(cache / f"{k}.png", tuple(json.loads(meta(k).read_text(encoding="utf-8")))) for k in keys]


def build(tl: dict, public: Path, work: Path, out: Path, remotion_dir: Path, opts: dict, log) -> list[str]:
    """Trả lệnh FFmpeg (danh sách đối số) để xuất timeline -> out."""
    W, H, fps = int(tl["width"]), int(tl["height"]), int(tl.get("fps") or 30)
    tracks = {t["id"]: (i, t) for i, t in enumerate(tl["tracks"])}
    clips = [c for c in tl["clips"] if c.get("track") in tracks]
    D = float(tl.get("_len") or max((c["start"] + c["dur"] for c in clips), default=1))
    vis = [c for c in clips if c["type"] in ("video", "image", "text", "cover") and not tracks[c["track"]][1].get("hidden")
           and not (c["type"] == "cover" and c.get("mode") == "erase")]
    vis.sort(key=lambda c: (-tracks[c["track"]][0], c["start"]))       # track cuối mảng vẽ trước (nằm dưới)
    texts = [c for c in vis if c["type"] == "text"]
    pngs = dict(zip([c["id"] for c in texts], text_stills(tl, texts, work, remotion_dir, public, log)))

    inputs, fc, amix = [], [], []

    def add(*a):
        inputs.extend(a)
        return sum(1 for x in inputs if x == "-i") - 1

    bg = tl.get("background") or "#000000"
    fc.append(f"color=c={bg}:s={W}x{H}:r={fps}:d={D:.3f},format=yuv420p[b0]")
    v, n = "[b0]", 0
    infos = {}

    def info(src):
        if src not in infos:
            infos[src] = probe(public / src)
        return infos[src]

    def timed(label_in, c, extra=""):
        """đặt đoạn hình vào đúng giờ trên timeline + mờ vào/ra + độ trong."""
        s, d = c["start"], c["dur"]
        f = [extra] if extra else []
        if float(c.get("fadeIn") or 0) or float(c.get("fadeOut") or 0) or float(c.get("opacity", 1)) < 1 or c.get("alpha"):
            f.append("format=yuva420p")
        if float(c.get("fadeIn") or 0):
            f.append(f"fade=t=in:st=0:d={float(c['fadeIn']):.3f}:alpha=1")
        if float(c.get("fadeOut") or 0):
            f.append(f"fade=t=out:st={max(d - float(c['fadeOut']), 0):.3f}:d={float(c['fadeOut']):.3f}:alpha=1")
        op = float(c.get("opacity", 1))
        if op < 1:
            f.append(f"colorchannelmixer=aa={op:.3f}")
        f.append(f"setpts=PTS+{s:.3f}/TB")
        return f"{label_in}{','.join(f)}"

    for c in vis:
        n += 1
        s, d = float(c["start"]), float(c["dur"])
        en = f"enable='between(t,{s:.3f},{s + d:.3f})'"
        if c["type"] in ("video", "image"):
            f = public / c["src"]
            if not f.is_file():
                continue
            nf = info(c["src"])
            sp = float(c.get("speed") or 1)
            if c["type"] == "image":
                k = add("-loop", "1", "-t", f"{d:.3f}", "-i", str(f))
                src = f"[{k}:v]fps={fps}"
            else:
                span = d * sp
                loop = ["-stream_loop", "-1"] if c.get("loop") and c.get("srcDur") and (float(c["srcDur"]) - float(c.get("in") or 0)) < span else []
                k = add(*loop, "-ss", f"{float(c.get('in') or 0):.3f}", "-t", f"{span:.3f}", "-i", str(f))
                src = f"[{k}:v]setpts=(PTS-STARTPTS)/{sp:.4f},fps={fps},trim=duration={d:.3f}"
            fc.append(f"{src},split[s{n}a][s{n}b]")
            dw, dh = _fit_size(c, nf["width"], nf["height"], W, H)
            x = float(c.get("x", 50)) / 100 * W - dw / 2
            y = float(c.get("y", 50)) / 100 * H - dh / 2
            full = x <= 0.5 and y <= 0.5 and x + dw >= W - 0.5 and y + dh >= H - 0.5
            if c.get("bgBlur") and (c.get("fit") or "cover") == "contain" and not full:   # nền mờ phía sau (phủ kín, tối 30%)
                bw, bh = round(W * 1.15 / 2) * 2, round(H * 1.15 / 2) * 2
                fc.append(f"[s{n}b]scale={bw // 4}:{bh // 4}:force_original_aspect_ratio=increase,crop={bw // 4}:{bh // 4},"
                          f"gblur=sigma={float(c['bgBlur']) / 4:.2f},scale={bw}:{bh},eq=brightness=-0.3:saturation=1," + timed("", c) + f"[bg{n}]")
                fc.append(f"{v}[bg{n}]overlay=(W-w)/2:(H-h)/2:eof_action=pass:{en}[v{n}a]")
                v = f"[v{n}a]"
            else:
                fc.append(f"[s{n}b]nullsink")
            fc.append(f"[s{n}a]scale={dw}:{dh}," + timed("", c) + f"[m{n}]")
            fc.append(f"{v}[m{n}]overlay={x:.1f}:{y:.1f}:eof_action=pass:{en}[v{n}]")
            v = f"[v{n}]"
            if float(c.get("dim") or 0):
                fc.append(f"{v}drawbox=x=0:y=0:w=iw:h=ih:color=black@{float(c['dim']):.3f}:t=fill:{en}[v{n}d]")
                v = f"[v{n}d]"
        elif c["type"] == "text":
            ti = c.get("title") or {}
            png, (tx, ty) = pngs[c["id"]]
            k = add("-loop", "1", "-t", f"{d:.3f}", "-i", str(png))
            fi = {**c, "fadeIn": ti.get("inDur", 0.5) if ti.get("animIn", ti.get("animation", "fade")) == "fade" else 0,
                  "fadeOut": ti.get("outDur", 0.5) if ti.get("animOut", "fade") == "fade" else 0}
            fc.append(timed(f"[{k}:v]fps={fps},", fi) + f"[t{n}]")
            fc.append(f"{v}[t{n}]overlay={tx}:{ty}:eof_action=pass:{en}[v{n}]")
            v = f"[v{n}]"
        else:   # lớp che mờ: cắt vùng khung hình bên dưới -> làm mờ + tối -> đè lại qua mặt nạ viền mềm
            # viền mềm toả RA NGOÀI khung: lõi che kín đúng khung đã vẽ (chữ sát mép không bị lộ)
            bw, bh = max(float(c.get("w", 80)) / 100 * W, 4), max(float(c.get("h", 14)) / 100 * H, 4)
            bx, by = float(c.get("x", 50)) / 100 * W - bw / 2, float(c.get("y", 85)) / 100 * H - bh / 2
            f = float(c.get("feather", 0.3)) * min(bw, bh) / 2
            cx, cy = max(int(bx - f), 0) // 2 * 2, max(int(by - f), 0) // 2 * 2
            cw = max((min(int(bx + bw + f + 1), W) - cx) // 2 * 2, 4)
            ch = max((min(int(by + bh + f + 1), H) - cy) // 2 * 2, 4)
            mp = work / f"mask{n}.png"
            _mask(mp, cw, ch, (bx - cx, by - cy, bw, bh), f)
            k = add("-loop", "1", "-t", f"{d:.3f}", "-i", str(mp))
            dk = float(c.get("darken", 0.15))
            fc.append(f"{v}split[c{n}a][c{n}b]")
            fc.append(f"[c{n}b]trim=start={s:.3f}:end={s + d:.3f},crop={cw}:{ch}:{cx}:{cy},scale={max(cw // 2, 2)}:{max(ch // 2, 2)},gblur=sigma={max(float(c.get('blur', 14)), 0.5) / 2:.2f},scale={cw}:{ch},"
                      f"drawbox=x=0:y=0:w=iw:h=ih:color=black@{dk:.3f}:t=fill,format=yuva420p[c{n}r]")
            fc.append(f"[{k}:v]fps={fps},format=gray,scale={cw}:{ch},setpts=PTS+{s:.3f}/TB[c{n}m]")
            fc.append(f"[c{n}r][c{n}m]alphamerge[c{n}x]")
            fc.append(f"[c{n}a][c{n}x]overlay={cx}:{cy}:eof_action=pass:{en}[v{n}]")
            v = f"[v{n}]"

    # ---- âm thanh: tiếng của clip video + clip âm thanh ----
    for c in clips:
        tr = tracks[c["track"]][1]
        if c["type"] not in ("video", "audio") or tr.get("muted") or not c.get("src"):
            continue
        vol = float(c.get("volume", 1)) * float(tr.get("volume", 1))
        f = public / c["src"]
        if vol <= 0 or not f.is_file() or not info(c["src"]).get("has_audio", c["type"] == "audio"):
            continue
        sp, d = float(c.get("speed") or 1), float(c["dur"])
        loop = ["-stream_loop", "-1"] if c.get("loop") else []
        k = add(*loop, "-ss", f"{float(c.get('in') or 0):.3f}", "-t", f"{d * sp:.3f}", "-i", str(f))
        ms = int(float(c["start"]) * 1000)
        af = [f"asetpts=PTS-STARTPTS"]
        a, tt = sp, []
        while a > 2:
            tt.append("atempo=2"); a /= 2
        while a < 0.5:
            tt.append("atempo=0.5"); a /= 0.5
        if abs(a - 1) > 1e-3:
            tt.append(f"atempo={a:.4f}")
        af += tt + [f"atrim=duration={d:.3f}", f"volume={vol:.3f}"]
        if float(c.get("fadeIn") or 0):
            af.append(f"afade=t=in:st=0:d={float(c['fadeIn']):.3f}")
        if float(c.get("fadeOut") or 0):
            af.append(f"afade=t=out:st={max(d - float(c['fadeOut']), 0):.3f}:d={float(c['fadeOut']):.3f}")
        af += [AFMT, f"adelay={ms}|{ms}"]
        fc.append(f"[{k}:a]{','.join(af)}[a{len(amix)}]")
        amix.append(f"[a{len(amix)}]")
    fc.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={D:.3f}[asil]")
    fc.append("[asil]" + "".join(amix) + f"amix=inputs={len(amix) + 1}:normalize=0:duration=first[aout]")

    ow, oh = int(opts.get("outWidth") or W), int(opts.get("outHeight") or H)
    fc.append(f"{v}" + (f"scale={ow}:{oh}," if (ow, oh) != (W, H) else "") + "format=yuv420p[vout]")
    (work / "fast_filter.txt").write_text(";\n".join(fc), encoding="utf-8")
    enc = opts.get("enc") or ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    return [FFMPEG, "-hide_banner", "-y", "-filter_complex_threads", str(os.cpu_count() or 4), *inputs, "-/filter_complex", str(work / "fast_filter.txt"),
            "-map", "[vout]", "-map", "[aout]", "-t", f"{D:.3f}", "-r", str(fps), *enc,
            "-c:a", "aac", "-b:a", opts.get("abr", "192k"), "-movflags", "+faststart", str(out)]


if __name__ == "__main__":   # python fast_export.py spec.json  (chạy nền từ export_timeline, lỗi -> mã thoát 1 -> Remotion)
    import sys
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    tl = json.loads(Path(spec["timeline"]).read_text(encoding="utf-8"))
    if spec.get("range"):
        tl = cut(tl, *map(float, spec["range"]))
    work = Path(spec["work"]); work.mkdir(parents=True, exist_ok=True)
    try:
        cmd = build(tl, Path(spec["public"]), work, Path(spec["out"]), Path(spec["remotion"]), spec.get("opts") or {}, sys.stdout)
        rc, hw = 1, qsv_enc(spec.get("opts") or {})
        if hw:   # mã hoá bằng GPU Intel (Quick Sync): nhanh ~3 lần x264 trên CPU, chất lượng gần như như nhau
            i = cmd.index("-c:v")
            print("[fast] ffmpeg xuất nhanh (Intel Quick Sync)…", flush=True)
            rc = subprocess.run(cmd[:i] + hw + cmd[i + 6:], stdout=sys.stdout, stderr=subprocess.STDOUT, creationflags=NOWIN).returncode
            if rc:
                print("[fast] Quick Sync lỗi -> mã hoá bằng CPU (x264)", flush=True)
        if rc:
            print("[fast] ffmpeg xuất nhanh…", flush=True)
            rc = subprocess.run(cmd, stdout=sys.stdout, stderr=subprocess.STDOUT, creationflags=NOWIN).returncode
    except Exception as e:  # noqa: BLE001
        print(f"[fast] lỗi: {e}", flush=True)
        rc = 1
    if rc:
        Path(spec["out"]).unlink(missing_ok=True)
        print("[fast] xuất nhanh lỗi -> chuyển sang Remotion", flush=True)
    sys.exit(rc)
