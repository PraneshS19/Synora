import re
from pathlib import Path


def sanitize_error_message(msg: str) -> str:
    """Remove local filesystem paths and sensitive patterns from user-facing error messages."""
    if not msg:
        return "An unexpected error occurred."
    cleaned = re.sub(r"[A-Za-z]:\\[^\s'\"<>|]+", lambda m: Path(m.group(0)).name, str(msg))
    cleaned = re.sub(r"/(?:[\w.\-]+/)+[\w.\-]+", lambda m: Path(m.group(0)).name, cleaned)
    return cleaned


def safe_download_filename(filename: str, fallback: str = "download.bin") -> str:
    """Sanitize a filename for safe use in Content-Disposition headers."""
    base = Path(filename or fallback).name
    base = re.sub(r'[\r\n"\\;/<>:|?*]+', "_", base)
    base = re.sub(r"[^\x20-\x7E]", "_", base).strip(" ._")
    if not base:
        return fallback
    return base[:120]
