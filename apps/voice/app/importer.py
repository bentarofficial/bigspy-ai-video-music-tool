"""Read text from .txt / .docx / .srt files into plain paragraphs."""
import re
from pathlib import Path


def read_text(path: str) -> str:
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        from docx import Document

        return "\n".join(par.text for par in Document(str(p)).paragraphs if par.text.strip())
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if ext == ".srt":
        lines = []
        for block in re.split(r"\r?\n\s*\r?\n", text):
            rows = [r.strip() for r in block.strip().splitlines()]
            rows = [r for r in rows if r and not r.isdigit() and "-->" not in r]
            if rows:
                lines.append(re.sub(r"<[^>]+>", "", " ".join(rows)))
        return "\n".join(lines)
    return text
