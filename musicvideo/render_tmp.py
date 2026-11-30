"""Giữ ổ đĩa gọn khi render bằng Remotion.

- Remotion chép NGUYÊN thư mục public (clip của mọi dự án, vài GB) vào thư mục tạm mỗi lần render
  -> dùng thư mục public tối giản chỉ chứa file dự án cần (hardlink, không tốn dung lượng).
- Mỗi lần render để lại bản đóng gói webpack, hồ sơ Chrome, kho frame trong thư mục tạm; render lỗi
  hoặc bị dừng thì không bao giờ được dọn -> tích lại hàng chục GB rồi đầy ổ (ENOSPC).
"""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

# Thư mục tạm Remotion / Puppeteer tạo ra (đều có thể xoá khi không có render nào đang chạy)
LEFTOVER_PREFIXES = ("remotion-", "puppeteer_dev_chrome_profile-", "react-motion-")


def _walk_strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _walk_strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _walk_strings(v)


def minimal_public(public_dir: Path, dst: Path, data) -> Path:
    """Tạo `dst` chỉ chứa các file trong `public_dir` mà `data` (props / timeline) nhắc tới."""
    shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True, exist_ok=True)
    root = public_dir.resolve()
    for s in set(_walk_strings(data)):
        if not s or len(s) > 400 or s.startswith(("http:", "https:", "data:", "blob:", "#")):
            continue
        try:
            f = (public_dir / s).resolve()
        except (OSError, ValueError):
            continue
        if root not in f.parents or not f.is_file():
            continue
        out = dst / s
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(f, out)
        except OSError:  # khác ổ đĩa / không hỗ trợ hardlink
            shutil.copy2(f, out)
    return dst


def clean_leftovers(tmp_dir: Path, older_than: float = 900) -> int:
    """Xoá thư mục tạm Remotion/Chrome cũ hơn `older_than` giây (không đụng render đang chạy). Trả về số byte đã xoá."""
    freed, now = 0, time.time()
    try:
        entries = list(tmp_dir.iterdir())
    except OSError:
        return 0
    for p in entries:
        if not p.name.startswith(LEFTOVER_PREFIXES):
            continue
        try:
            if now - p.stat().st_mtime < older_than:
                continue
            size = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
            freed += size
        except OSError:
            continue  # đang bị khoá (render khác đang dùng) -> bỏ qua
    return freed
