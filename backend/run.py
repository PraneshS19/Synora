import uvicorn
from app.config import settings
from app.utils import refresh_windows_ffmpeg_path

if __name__ == "__main__":
    if settings.HOST not in {"127.0.0.1", "localhost"}:
        raise SystemExit("SYNORA must bind to a loopback host (127.0.0.1 or localhost).")
    refresh_windows_ffmpeg_path()
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT)
