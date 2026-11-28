import os
import re
import shutil
from pathlib import Path


def refresh_windows_ffmpeg_path() -> str | None:
    """
    On Windows, WinGet installs FFmpeg into User PATH or LocalAppData Packages,
    which un-restarted shells do not inherit. Refresh Process PATH cleanly if
    ffmpeg is not yet visible via shutil.which.
    """
    existing = shutil.which("ffmpeg")
    if existing:
        return existing
    if os.name != "nt":
        return None

    candidate_dirs: list[Path] = []
    # 1. Inspect Machine and User PATH registry entries without spawning subprocesses
    try:
        import winreg

        for root, subkey in (
            (winreg.HKEY_CURRENT_USER, r"Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ):
            try:
                with winreg.OpenKey(root, subkey) as key:
                    val, _ = winreg.QueryValueEx(key, "Path")
                    for entry in str(val).split(";"):
                        cleaned = os.path.expandvars(entry.strip())
                        if cleaned:
                            candidate_dirs.append(Path(cleaned))
            except OSError:
                continue
    except Exception:
        pass

    # 2. Check standard WinGet Links / Packages directories
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        links_dir = Path(local_app_data) / "Microsoft" / "WinGet" / "Links"
        candidate_dirs.append(links_dir)
        pkg_root = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
        if pkg_root.exists():
            for pkg_dir in pkg_root.glob("*FFmpeg*"):
                for exe in pkg_dir.rglob("ffmpeg.exe"):
                    candidate_dirs.append(exe.parent)

    current_path = os.environ.get("PATH", "")
    for directory in candidate_dirs:
        if (directory / "ffmpeg.exe").is_file():
            dir_str = str(directory)
            if dir_str.lower() not in current_path.lower():
                os.environ["PATH"] = f"{dir_str}{os.pathsep}{current_path}" if current_path else dir_str
            return str(directory / "ffmpeg.exe")
    return None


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
