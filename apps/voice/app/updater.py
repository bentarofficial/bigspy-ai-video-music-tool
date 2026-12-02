"""In-app updates from GitHub Releases.

Only published releases (created when the owner explicitly releases a version tag)
are ever offered; ordinary commits never reach users.

Testing without a real release: set BIGSPY_UPDATE_URL to a local JSON file (or URL) shaped
like GitHub's /releases/latest response.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from packaging.version import InvalidVersion, Version

from .version import GITHUB_REPO, __version__

API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "BigspyAIVoiceStudio-Updater"}


def _open(url, timeout=15):
    if os.path.exists(url):  # local test fixture
        return open(url, "rb")
    if url.startswith("file:"):
        return open(url[5:].lstrip("/") if os.name == "nt" else url[5:], "rb")
    return urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout)


def _get(url):
    with _open(url) as r:
        return json.loads(r.read().decode("utf-8"))


def _no_update():
    return {"available": False, "current": __version__, "latest": __version__, "notes": "", "url": None,
            "size": 0, "sha256": None}


def parse_release(rel: dict, current: str = __version__) -> dict:
    tag = str(rel.get("tag_name", "")).lstrip("vV")
    try:
        newer = Version(tag) > Version(current)
    except InvalidVersion:
        newer = False
    assets = rel.get("assets") or []
    asset = next((a for a in assets if a["name"].lower().endswith("setup.exe")), None)
    sums = next((a for a in assets if a["name"].upper() == "SHA256SUMS.TXT"), None)
    return {
        "available": bool(newer and asset),
        "current": current,
        "latest": tag,
        "notes": rel.get("body") or "",
        "url": asset["browser_download_url"] if asset else None,
        "name": asset["name"] if asset else None,
        "size": asset["size"] if asset else 0,
        "sums_url": sums["browser_download_url"] if sums else None,
    }


def check():
    """Return update info dict, or {'available': False}."""
    try:
        rel = _get(os.environ.get("BIGSPY_UPDATE_URL") or API)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # no release published yet
            return _no_update()
        raise
    return parse_release(rel)


def expected_hash(sums_url, name):
    if not sums_url:
        return None
    with _open(sums_url) as r:
        for line in r.read().decode("utf-8", "replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[-1].lstrip("*") == name:
                return parts[0].lower()
    return None


def download_and_install(url, progress=None, sums_url=None, name=None):
    """Download the installer, verify it, launch it silently and quit so it can replace files."""
    if not getattr(sys, "frozen", False) and not os.environ.get("BIGSPY_UPDATE_URL"):
        raise RuntimeError("Chỉ cập nhật được khi chạy bản đã cài (.exe)")
    final = Path(tempfile.gettempdir()) / "BigspyAIVoiceStudio-Setup.exe"
    part = final.with_suffix(".part")
    h = hashlib.sha256()
    with _open(url, timeout=60) as r, open(part, "wb") as f:
        total = int(getattr(r, "headers", {}).get("Content-Length") or 0) if hasattr(r, "headers") else 0
        done = 0
        while chunk := r.read(1 << 16):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total)
    want = expected_hash(sums_url, name or os.path.basename(url))
    if want and h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise RuntimeError("File cập nhật tải về bị lỗi (sai mã kiểm tra). Hãy thử lại.")
    part.replace(final)
    if os.environ.get("BIGSPY_UPDATE_DRYRUN"):
        return str(final)
    subprocess.Popen(
        [str(final), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
    )
    os._exit(0)
