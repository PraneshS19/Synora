import uvicorn
from app.config import settings
from app.utils import refresh_windows_ffmpeg_path

if __name__ == "__main__":
    refresh_windows_ffmpeg_path()
    uvicorn.run("app.main:app", host=settings.HOST, port=settings.PORT, reload=True)
