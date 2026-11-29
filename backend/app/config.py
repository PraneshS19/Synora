import os
from pathlib import Path
from dotenv import load_dotenv

# Base backend directory
BACKEND_DIR = Path(__file__).resolve().parent.parent

# Load .env file
load_dotenv(BACKEND_DIR / ".env")

class Settings:
    HOST: str = os.getenv("HOST", "127.0.0.1")
    PORT: int = int(os.getenv("PORT", "8000"))
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
        ).split(",")
        if origin.strip()
    ]

    # Storage paths
    UPLOAD_DIR: Path = BACKEND_DIR / os.getenv("UPLOAD_DIR", "data/uploads")
    REDACTED_DIR: Path = BACKEND_DIR / os.getenv("REDACTED_DIR", "data/redacted")
    DATABASE_PATH: Path = BACKEND_DIR / os.getenv("DATABASE_PATH", "data/synora.db")
    MAX_DOC_SIZE_MB: int = int(os.getenv("MAX_DOC_SIZE_MB", "20"))
    MAX_AUDIO_SIZE_MB: int = int(os.getenv("MAX_AUDIO_SIZE_MB", "200"))
    MAX_PDF_PAGES: int = int(os.getenv("MAX_PDF_PAGES", "500"))
    MAX_ZIP_UNCOMPRESSED_MB: int = int(os.getenv("MAX_ZIP_UNCOMPRESSED_MB", "150"))

    # Provider selections
    EMBEDDING_PROVIDER: str = os.getenv("EMBEDDING_PROVIDER", "local").lower()
    SENTENCE_TRANSFORMER_MODEL: str = os.getenv("SENTENCE_TRANSFORMER_MODEL", "BAAI/bge-small-en-v1.5")
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "auto").lower()
    LLM_MODEL: str = os.getenv("LLM_MODEL", "auto")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "")
    LLM_CONTEXT_SIZE: int = int(os.getenv("LLM_CONTEXT_SIZE", "4096"))
    LLM_MAX_OUTPUT_TOKENS: int = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "768"))
    LLM_TIMEOUT_SECONDS: int = int(os.getenv("LLM_TIMEOUT_SECONDS", "120"))
    LLM_CPU_THREADS: int = int(os.getenv("LLM_CPU_THREADS", str(min(os.cpu_count() or 2, 6))))
    LLM_MAX_PENDING_REQUESTS: int = int(os.getenv("LLM_MAX_PENDING_REQUESTS", "2"))
    LLM_REASONING_EFFORT: str = os.getenv("LLM_REASONING_EFFORT", "")
    SENTENCE_TRANSFORMER_REVISION: str = os.getenv("SENTENCE_TRANSFORMER_REVISION", "")
    SENTENCE_TRANSFORMER_QUERY_PREFIX: str = os.getenv("SENTENCE_TRANSFORMER_QUERY_PREFIX", "")
    RERANKER_MODEL: str = os.getenv("RERANKER_MODEL", "")
    RERANKER_REVISION: str = os.getenv("RERANKER_REVISION", "")
    TRANSLATION_PROVIDER: str = os.getenv("TRANSLATION_PROVIDER", "local").lower()
    AUDIO_PROVIDER: str = os.getenv("AUDIO_PROVIDER", "none").lower()
    SHIELD_NER_PROVIDER: str = os.getenv("SHIELD_NER_PROVIDER", "auto").lower()
    SHIELD_OCR_PROVIDER: str = os.getenv("SHIELD_OCR_PROVIDER", "auto").lower()

    INDICTRANS2_EN_INDIC_MODEL: str = os.getenv("INDICTRANS2_EN_INDIC_MODEL", "prajdabre/rotary-indictrans2-en-indic-dist-200M")
    INDICTRANS2_INDIC_EN_MODEL: str = os.getenv("INDICTRANS2_INDIC_EN_MODEL", "prajdabre/rotary-indictrans2-indic-en-dist-200M")
    WHISPER_MODEL_SIZE: str = os.getenv("WHISPER_MODEL_SIZE", "base")
    WHISPER_DEVICE: str = os.getenv("WHISPER_DEVICE", "auto").lower()
    MAX_AUDIO_MINUTES: int = int(os.getenv("MAX_AUDIO_MINUTES", "180"))

settings = Settings()

# Ensure directories exist
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.REDACTED_DIR.mkdir(parents=True, exist_ok=True)
settings.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
