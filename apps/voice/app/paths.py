import os
import sys
from pathlib import Path

from .version import APP_ID


def resource_dir() -> Path:
    """Folder holding bundled files (ui/), both from source and inside PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Per-user writable data: cloned voices, outputs, history. Survives updates."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    d = Path(base) / APP_ID
    for sub in ("voices", "outputs"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d
