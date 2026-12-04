"""Pexels video search via the official API. No scraping or account cookies."""
import hashlib
import json
import math
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests

API = "https://api.pexels.com/v1/videos/search"
MAX_CLIP = 100 * 1024 * 1024
CACHE_TTL = 24 * 3600


def _cdn(url):
    p = urlsplit(str(url))
    return (p.scheme == "https" and p.hostname in {"videos.pexels.com", "player.vimeo.com"}
            and p.username is None and p.password is None and p.port in (None, 443))


class Pexels:
    def __init__(self, key: str, cache_dir: Path):
        if not key.strip():
            raise ValueError("Chưa có PEXELS_API_KEY. Thêm vào .env rồi mở lại Studio.")
        self.key = key.strip()
        self.cache_dir = cache_dir / "pexels"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def search(self, query: str, page=1):
        q = query.strip()[:100]
        key = hashlib.sha256(f"{q.casefold()}|{page}|landscape".encode()).hexdigest()
        dest = self.cache_dir / (key + ".json")
        try:
            if time.time() - dest.stat().st_mtime < CACHE_TTL:
                data = json.loads(dest.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
        except (OSError, ValueError):
            pass
        try:
            with requests.get(API, headers={"Authorization": self.key},
                              allow_redirects=False,
                              params={"query": q, "orientation": "landscape", "size": "medium",
                                      "per_page": 35, "page": page}, timeout=(8, 25)) as response:
                if response.status_code in (401, 403):
                    raise ValueError("Pexels từ chối API key. Kiểm tra key trong .env.")
                if response.status_code == 429:
                    raise ValueError("Pexels đã đạt giới hạn API. Thử lại sau hoặc chọn nền tĩnh.")
                response.raise_for_status()
                data = response.json()["videos"]
                if not isinstance(data, list):
                    raise TypeError("videos")
        except (requests.RequestException, TypeError, KeyError, requests.exceptions.JSONDecodeError) as exc:
            raise ValueError("Không lấy được kết quả từ API Pexels. Kiểm tra mạng và thử lại.") from exc
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(dest)
        return data

    @staticmethod
    def variants(hit):
        files = []
        for f in hit.get("video_files") or []:
            try:
                w, h = int(f.get("width") or 0), int(f.get("height") or 0)
                if (h >= 540 and 1.32 <= w / h <= 2.35 and f.get("file_type") == "video/mp4"
                        and _cdn(f.get("link", ""))):
                    files.append(f)
            except (TypeError, ValueError):
                continue
        return sorted(files, key=lambda f: abs(int(f["height"]) - 720))

    @staticmethod
    def download(url: str, dest: Path):
        # Redirects are allowed only to vetted video hosts; never carry the API key.
        from urllib.parse import urljoin
        tmp = dest.with_suffix(".part")
        try:
            for _ in range(4):
                if not _cdn(url):
                    raise ValueError("Pexels trả về máy chủ video không được hỗ trợ.")
                with requests.get(url, stream=True, allow_redirects=False,
                                  timeout=(8, 35)) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers["Location"])
                        continue
                    response.raise_for_status()
                    n = 0
                    with tmp.open("wb") as out:
                        for chunk in response.iter_content(256 * 1024):
                            n += len(chunk)
                            if n > MAX_CLIP:
                                raise ValueError("Cảnh Pexels quá 100 MB.")
                            out.write(chunk)
                    if not n:
                        raise ValueError("Cảnh Pexels rỗng.")
                    tmp.replace(dest)
                    return
            raise ValueError("Pexels chuyển hướng tải xuống quá nhiều lần.")
        finally:
            tmp.unlink(missing_ok=True)

    def collect(self, queries, total, overlap, dest, excluded=()):
        """Use each source once and disclose shortages, never silently loop footage."""
        taken = set(excluded)
        clips = []
        seconds = 0.0
        for query, page in queries:
            hits = self.search(query, page)
            for hit in hits:
                try:
                    ident, full = int(hit["id"]), float(hit["duration"])
                except (KeyError, TypeError, ValueError):
                    continue
                if ident <= 0 or ident in taken or not 8 <= full <= 900:
                    continue
                taken.add(ident)
                variants = self.variants(hit)
                if not variants:
                    continue
                # Keep a small safety trim and don't let very long b-roll dominate.
                remaining = total - seconds + (overlap if clips else 0)
                frames = math.floor(min(full - .45, 24.0, remaining) * 24 + 1e-6)
                use = frames / 24
                if use <= (overlap if clips else 0):
                    continue
                path = dest / f"pexels-{ident}.mp4"
                try:
                    self.download(variants[0]["link"], path)
                except (requests.RequestException, ValueError):
                    continue
                user = hit.get("user") or {}
                clips.append({"id": ident, "path": path.name, "seconds": use,
                              "url": hit.get("url", ""), "creator": user.get("name", ""),
                              "creator_url": user.get("url", "")})
                seconds += use - (overlap if len(clips) > 1 else 0)
                if seconds >= total - .025:
                    return clips
        raise ValueError("Không đủ cảnh Pexels mới cho cả bài. Đổi chủ đề hoặc chọn nền tĩnh; app không lặp cảnh.")
