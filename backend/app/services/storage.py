import io
import uuid
import sqlite3
import shutil
import subprocess
import zipfile
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
from typing import Optional
from fastapi import HTTPException, UploadFile

from app.config import settings
from app.models.schemas import UploadedFileResponse

# Supported extensions by category
DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt"}
TRANSCRIPT_EXTENSIONS = {".txt", ".docx", ".pdf", ".vtt", ".srt"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a"}

ALLOWED_EXTENSIONS_BY_MODULE = {
    "rag": DOCUMENT_EXTENSIONS,
    "translate": DOCUMENT_EXTENSIONS,
    "meeting": TRANSCRIPT_EXTENSIONS.union(AUDIO_EXTENSIONS),
    "change": DOCUMENT_EXTENSIONS,
    "shield": DOCUMENT_EXTENSIONS,
}

class StorageService:
    def __init__(self):
        self.db_path = settings.DATABASE_PATH
        self.upload_dir = settings.UPLOAD_DIR
        self._init_db()

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("CREATE TABLE IF NOT EXISTS app_preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            cursor.execute("""CREATE TABLE IF NOT EXISTS rag_conversations (
                id TEXT PRIMARY KEY, collection_id TEXT NOT NULL,
                questions_json TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 0
            )""")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS uploaded_files (
                    id TEXT PRIMARY KEY,
                    original_name TEXT NOT NULL,
                    internal_name TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    size INTEGER NOT NULL,
                    module TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS rag_collections (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    embedding_provider TEXT,
                    embedding_dim INTEGER,
                    embedding_model TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # Safely migrate existing databases if columns are missing
            for col_name, col_type in [
                ("embedding_provider", "TEXT"),
                ("embedding_dim", "INTEGER"),
                ("embedding_model", "TEXT"),
                ("embedding_config", "TEXT"),
            ]:
                try:
                    cursor.execute(f"ALTER TABLE rag_collections ADD COLUMN {col_name} {col_type}")
                except sqlite3.OperationalError:
                    pass
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS rag_collection_files (
                    collection_id TEXT NOT NULL,
                    file_id TEXT NOT NULL,
                    PRIMARY KEY (collection_id, file_id)
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    id TEXT PRIMARY KEY,
                    collection_id TEXT NOT NULL,
                    file_id TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    page_number INTEGER,
                    section_title TEXT,
                    text TEXT NOT NULL,
                    embedding_json TEXT
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS translation_jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    source_lang TEXT NOT NULL,
                    target_lang TEXT NOT NULL,
                    segments_json TEXT,
                    error TEXT,
                    source_file_name TEXT,
                    source_file_ext TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # Safely migrate existing databases (add columns if missing)
            for col_name, col_type in [
                ("source_file_name", "TEXT"),
                ("source_file_ext", "TEXT"),
            ]:
                try:
                    cursor.execute(
                        f"ALTER TABLE translation_jobs ADD COLUMN {col_name} {col_type}"
                    )
                except sqlite3.OperationalError:
                    pass
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS meeting_jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    draft_json TEXT,
                    error TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # Safely migrate meeting_jobs columns if missing
            for col_name, col_type in [
                ("transcript", "TEXT"),
                ("audio_file_name", "TEXT"),
                ("updated_at", "TIMESTAMP"),
                ("processing_json", "TEXT"),
            ]:
                try:
                    cursor.execute(
                        f"ALTER TABLE meeting_jobs ADD COLUMN {col_name} {col_type}"
                    )
                except sqlite3.OperationalError:
                    pass
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS change_jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    original_file_id TEXT NOT NULL,
                    revised_file_id TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    revised_name TEXT NOT NULL,
                    result_json TEXT,
                    error TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS shield_jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    file_id TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_ext TEXT NOT NULL,
                    scan_json TEXT,
                    redaction_json TEXT,
                    verification_json TEXT,
                    redacted_path TEXT,
                    sanitized_txt_path TEXT,
                    error TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()

    def validate_file_content(self, filename: str, ext: str, content: bytes, module: str):
        # 0. Empty file check
        if not content or len(content.strip()) == 0:
            raise HTTPException(
                status_code=400,
                detail=f"File '{filename}' is empty. Please upload a file containing usable content."
            )

        # 1. Size check
        size_mb = len(content) / (1024 * 1024)
        max_size = settings.MAX_AUDIO_SIZE_MB if ext in AUDIO_EXTENSIONS else settings.MAX_DOC_SIZE_MB
        if size_mb > max_size:
            raise HTTPException(
                status_code=400,
                detail=f"File '{filename}' ({size_mb:.1f} MB) exceeds maximum allowed size of {max_size} MB."
            )

        # 2. Magic byte / header check
        if ext == ".pdf":
            if not content.startswith(b"%PDF-"):
                raise HTTPException(status_code=400, detail=f"File '{filename}' is not a valid PDF document.")
        elif ext == ".docx":
            if not content.startswith(b"PK\x03\x04"):
                raise HTTPException(status_code=400, detail=f"File '{filename}' is not a valid DOCX document.")
            self._validate_docx_archive(filename, content)
        elif ext == ".wav":
            if not (content.startswith(b"RIFF") and b"WAVE" in content[:16]):
                raise HTTPException(status_code=400, detail=f"File '{filename}' is not a valid WAV audio file.")
            if len(content) < 44:
                raise HTTPException(status_code=400, detail=f"Audio file '{filename}' contains incomplete WAV header data.")
        elif ext == ".m4a":
            if len(content) < 8 or b"ftyp" not in content[:16]:
                raise HTTPException(status_code=400, detail=f"File '{filename}' is not a valid M4A audio file.")
        elif ext == ".mp3":
            # MP3 begins with ID3 or sync frame (0xFF 0xFB/0xF3/0xF2)
            has_id3 = content.startswith(b"ID3")
            has_sync = len(content) > 2 and content[0] == 0xFF and (content[1] & 0xE0 == 0xE0)
            if not (has_id3 or has_sync):
                raise HTTPException(status_code=400, detail=f"File '{filename}' is not a valid MP3 audio file.")
        elif ext in {".txt", ".vtt", ".srt"}:
            try:
                # Test text decodability
                decoded = content.decode("utf-8")
                if not decoded.strip():
                    raise HTTPException(status_code=400, detail=f"File '{filename}' contains only whitespace.")
            except UnicodeDecodeError:
                try:
                    decoded = content.decode("latin-1")
                    if not decoded.strip():
                        raise HTTPException(status_code=400, detail=f"File '{filename}' contains only whitespace.")
                except HTTPException:
                    raise
                except Exception:
                    raise HTTPException(status_code=400, detail=f"File '{filename}' contains unreadable binary data.")

        # Audio stream decodability check if ffmpeg is available
        if ext in AUDIO_EXTENSIONS and shutil.which("ffmpeg"):
            try:
                proc = subprocess.run(
                    ["ffmpeg", "-v", "error", "-protocol_whitelist", "pipe", "-i", "pipe:0",
                     "-t", "0.5", "-f", "null", "-"],
                    input=content,
                    capture_output=True,
                    timeout=5
                )
                if proc.returncode != 0:
                    err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
                    raise HTTPException(
                        status_code=400,
                        detail=f"Audio file '{filename}' is corrupt or cannot be decoded: {err_msg[:200] if err_msg else 'Invalid audio stream.'}"
                    )
            except subprocess.TimeoutExpired:
                raise HTTPException(status_code=400, detail=f"Audio file '{filename}' took too long to validate.")
            except HTTPException:
                raise
            except OSError as exc:
                raise HTTPException(status_code=400, detail="Audio validation could not execute FFmpeg.") from exc

    def _validate_docx_archive(self, filename: str, content: bytes):
        """Guard against corrupt DOCX archives and ZIP/decompression bombs."""
        max_uncompressed = settings.MAX_ZIP_UNCOMPRESSED_MB * 1024 * 1024
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                infos = zf.infolist()
                if len(infos) > 2500:
                    raise HTTPException(
                        status_code=400,
                        detail=f"DOCX archive '{filename}' contains too many entries ({len(infos)})."
                    )
                total_uncompressed = 0
                has_doc_xml = False
                for info in infos:
                    if info.filename == "word/document.xml":
                        has_doc_xml = True
                    if info.file_size < 0:
                        raise HTTPException(status_code=400, detail=f"DOCX archive '{filename}' has invalid entry metadata.")
                    total_uncompressed += info.file_size
                    if total_uncompressed > max_uncompressed:
                        raise HTTPException(
                            status_code=400,
                            detail=f"DOCX archive '{filename}' exceeds uncompressed size limit of {settings.MAX_ZIP_UNCOMPRESSED_MB} MB."
                        )
                    if info.compress_size > 1024 and (info.file_size / info.compress_size) > 120:
                        raise HTTPException(
                            status_code=400,
                            detail=f"DOCX archive '{filename}' rejected due to unsafe compression ratio."
                        )
                if not has_doc_xml:
                    raise HTTPException(
                        status_code=400,
                        detail=f"File '{filename}' is not a valid DOCX document (missing word/document.xml)."
                    )
        except HTTPException:
            raise
        except zipfile.BadZipFile:
            raise HTTPException(status_code=400, detail=f"File '{filename}' is a corrupted DOCX archive.")

    async def save_upload(self, upload_file: UploadFile, module: str) -> UploadedFileResponse:
        filename = (upload_file.filename or "unnamed").replace("\x00", "")
        # Sanitize filename and prevent path traversal
        safe_original_name = filename.replace("\\", "/").rsplit("/", 1)[-1][:200] or "unnamed"
        ext = Path(safe_original_name).suffix.lower()
        if module.lower() == "shield":
            safe_original_name = f"document{ext}"

        allowed_exts = ALLOWED_EXTENSIONS_BY_MODULE.get(module.lower())
        if not allowed_exts:
            raise HTTPException(status_code=400, detail=f"Invalid or unsupported module: '{module}'.")

        if ext not in allowed_exts:
            raise HTTPException(
                status_code=400,
                detail=f"File type '{ext}' is not supported for module '{module}'. Allowed: {', '.join(sorted(allowed_exts))}"
            )

        max_size = settings.MAX_AUDIO_SIZE_MB if ext in AUDIO_EXTENSIONS else settings.MAX_DOC_SIZE_MB
        max_bytes = max_size * 1024 * 1024
        if upload_file.size is not None and upload_file.size > max_bytes:
            raise HTTPException(status_code=400, detail=f"Upload exceeds maximum allowed size of {max_size} MB.")
        content = await upload_file.read(max_bytes + 1)
        self.validate_file_content(safe_original_name, ext, content, module)

        file_id = str(uuid.uuid4())
        internal_filename = f"{file_id}{ext}"
        destination = self.upload_dir / internal_filename

        with open(destination, "wb") as f:
            f.write(content)

        mime_type = upload_file.content_type or "application/octet-stream"

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO uploaded_files (id, original_name, internal_name, mime_type, size, module)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (file_id, safe_original_name, internal_filename, mime_type, len(content), module)
            )
            conn.commit()

        return UploadedFileResponse(
            id=file_id,
            name=safe_original_name,
            mimeType=mime_type,
            size=len(content),
            status="ready",
            module=module
        )

    def get_file_record(self, file_id: str, expected_module: Optional[str] = None) -> Optional[dict]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM uploaded_files WHERE id = ?", (file_id,))
            row = cursor.fetchone()
            if not row:
                return None
            record = dict(row)
            if expected_module and record["module"].lower() != expected_module.lower():
                raise HTTPException(
                    status_code=403,
                    detail=f"File '{record['original_name']}' belongs to module '{record['module']}' and cannot be accessed from '{expected_module}'."
                )
            return record

    def get_file_path(self, file_id: str) -> Optional[Path]:
        record = self.get_file_record(file_id)
        if not record:
            return None
        return self.upload_dir / record["internal_name"]

    def delete_upload(self, file_id: str) -> bool:
        record = self.get_file_record(file_id)
        if not record:
            return False
        file_path = self.upload_dir / record["internal_name"]
        if file_path.exists():
            try:
                file_path.unlink()
            except OSError as exc:
                raise HTTPException(status_code=500, detail="Uploaded file could not be deleted.") from exc
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM uploaded_files WHERE id = ?", (file_id,))
            conn.commit()
        return True

storage_service = StorageService()
