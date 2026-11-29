import importlib.util
import shutil
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import JSONResponse, Response as FastAPIResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import BACKEND_DIR, settings
from app.services.storage import storage_service
from app.services.rag_service import rag_service
from app.services.translation_service import translation_service
from app.services.meeting_service import meeting_service
from app.services.change_service import change_service
from app.services.change_report_builder import build_change_report
from app.services.shield_service import shield_service
from app.utils import refresh_windows_ffmpeg_path, safe_download_filename
from app.models.ai import ModelInventory, SelectModelRequest
from app.runtime.model_manager import model_manager
from app.runtime.requests import run_cancellable
from app.providers.local_ai import InferenceError
from starlette.concurrency import run_in_threadpool

refresh_windows_ffmpeg_path()
from app.models.schemas import (
    HealthResponse,
    UploadResponse,
    CreateCollectionRequest,
    CollectionResponse,
    QuestionRequest,
    QuestionResponse,
    CreateTranslationJobRequest,
    TranslationJobResponse,
    UpdateSegmentRequest,
    CreateMeetingJobRequest,
    MeetingJobResponse,
    UpdateMeetingDraftRequest,
    TranscribeAudioRequest,
    TranscribeAudioResponse,
    ChangeCompareRequest,
    ChangeJobResponse,
    ShieldScanRequest,
    ShieldJobResponse,
    ShieldRedactRequest,
    ShieldRedactResponse,
    ShieldVerificationReport,
)

app = FastAPI(
    title="SYNORA Institutional Intelligence API",
    version="2.0.0",
    description="Local-first backend services for ChangeLens, Institutional RAG, IndicShield, IndicTranslate, and ForumNotes.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.url.path.startswith("/api/") and origin and origin not in settings.CORS_ORIGINS:
        local_origins = {f"http://{host}:{settings.PORT}" for host in ("127.0.0.1", "localhost")}
        if origin not in local_origins:
            return JSONResponse({"detail": "Origin is not allowed."}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _has_pkg(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


# ==========================================
# Health Check Endpoint
# ==========================================

@app.get("/api/health", response_model=HealthResponse)
def health_check():
    spacy_model_ready = False
    if _has_pkg("spacy"):
        try:
            import spacy
            spacy_model_ready = spacy.util.is_package("en_core_web_sm")
        except Exception:
            spacy_model_ready = False

    ner_status = "presidio+spacy" if (_has_pkg("presidio_analyzer") and spacy_model_ready) else "pattern_only"
    ocr_status = (
        "tesseract"
        if (shutil.which("tesseract") and _has_pkg("pytesseract"))
        else ("rapidocr" if _has_pkg("rapidocr_onnxruntime") else "none")
    )
    inventory = model_manager.inventory()
    from app.providers.embeddings import _EMBEDDER_CACHE
    from app.providers.audio import _WHISPER_MODEL_CACHE
    from app.providers.translation import _INDICTRANS2_CACHE

    return HealthResponse(
        status="ok",
        version="2.0.0",
        modules=["change", "rag", "shield", "translate", "meeting"],
        providers={
            "change": "difflib-structural",
            "embeddings": settings.EMBEDDING_PROVIDER,
            "llm": settings.LLM_PROVIDER,
            "shieldNer": ner_status,
            "shieldOcr": ocr_status,
            "translation": settings.TRANSLATION_PROVIDER,
            "audio": settings.AUDIO_PROVIDER,
        },
        capabilities={
            "pymupdfRedaction": _has_pkg("pymupdf"),
            "presidioNer": _has_pkg("presidio_analyzer") and spacy_model_ready,
            "localOcr": ocr_status != "none",
            "sentenceTransformers": _has_pkg("sentence_transformers"),
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "whisper": _has_pkg("whisper") and bool(shutil.which("ffmpeg")),
            "localGeneration": inventory.ready,
        },
        readiness={
            "generation": "busy" if inventory.busy else ("available" if inventory.ready else "unavailable"),
            "generationDetail": inventory.message,
            "embeddings": "loaded" if _EMBEDDER_CACHE else "not_loaded",
            "translation": "loaded" if _INDICTRANS2_CACHE else "not_loaded",
            "audio": "loaded" if _WHISPER_MODEL_CACHE else "not_loaded",
        },
    )


# ==========================================
# Shared File Upload & Cleanup Endpoints
# ==========================================

@app.post("/api/uploads", response_model=UploadResponse)
async def upload_files(
    files: list[UploadFile] = File(...),
    module: str = Form(...)
):
    if not files:
        raise HTTPException(status_code=400, detail="No files were uploaded.")

    uploaded_records = []
    for file in files:
        rec = await storage_service.save_upload(file, module)
        uploaded_records.append(rec)

    return UploadResponse(files=uploaded_records)


@app.delete("/api/uploads/{file_id}")
def delete_uploaded_file(file_id: str):
    if not storage_service.delete_upload(file_id):
        raise HTTPException(status_code=404, detail="Uploaded file not found.")
    return {"deleted": True, "id": file_id}


# ==========================================
# Tool 1: ChangeLens Endpoints
# ==========================================

@app.post("/api/change/compare", response_model=ChangeJobResponse)
def compare_documents(req: ChangeCompareRequest):
    return change_service.compare_documents(
        original_file_id=req.originalFileId,
        revised_file_id=req.revisedFileId,
        ignore_whitespace=req.ignoreWhitespace,
        detect_moves=req.detectMoves,
    )


@app.get("/api/change/jobs/{job_id}", response_model=ChangeJobResponse)
def get_change_job(job_id: str):
    job = change_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Comparison job not found.")
    return job


@app.get("/api/change/jobs/{job_id}/download")
def download_change_report(job_id: str, format: str = "docx"):
    job = change_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Comparison job not found.")
    fmt = format.lower().lstrip(".")
    if fmt not in ("json", "docx", "txt"):
        raise HTTPException(status_code=400, detail="Unsupported export format. Choose 'docx', 'json', or 'txt'.")
    file_bytes, content_type, filename = build_change_report(job, fmt)
    return FastAPIResponse(
        content=file_bytes,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@app.delete("/api/change/jobs/{job_id}")
def delete_change_job(job_id: str):
    if not change_service.delete_job(job_id):
        raise HTTPException(status_code=404, detail="Comparison job not found.")
    return {"deleted": True, "id": job_id}


# ==========================================
# Tool 2: Institutional RAG Endpoints
# ==========================================

@app.get("/api/rag/collections", response_model=list[CollectionResponse])
def list_rag_collections():
    return rag_service.list_collections()


@app.post("/api/rag/collections", response_model=CollectionResponse)
def create_rag_collection(req: CreateCollectionRequest):
    return rag_service.create_collection(name=req.name, file_ids=req.fileIds)


@app.get("/api/rag/collections/{collection_id}", response_model=CollectionResponse)
def get_rag_collection(collection_id: str):
    col = rag_service.get_collection(collection_id)
    if not col:
        raise HTTPException(status_code=404, detail="Collection not found.")
    return col


@app.delete("/api/rag/collections/{collection_id}")
def delete_rag_collection(collection_id: str):
    if not rag_service.delete_collection(collection_id):
        raise HTTPException(status_code=404, detail="Collection not found.")
    return {"deleted": True, "id": collection_id}


@app.post("/api/rag/collections/{collection_id}/questions", response_model=QuestionResponse)
async def ask_rag_question(collection_id: str, req: QuestionRequest, request: Request):
    if req.processingMode == "enhanced":
        return await run_cancellable(request, lambda cancel: rag_service.answer_question(
            collection_id, req.question, req.processingMode, req.conversationId, req.retrievalMode, cancel))
    return await run_in_threadpool(rag_service.answer_question, collection_id, req.question)


@app.delete("/api/rag/collections/{collection_id}/conversations/{conversation_id}")
def reset_rag_conversation(collection_id: str, conversation_id: str):
    with storage_service._get_connection() as conn:
        changed = conn.execute("DELETE FROM rag_conversations WHERE id=? AND collection_id=?",
                               (conversation_id, collection_id)).rowcount
        if not changed:
            raise HTTPException(status_code=404, detail="Conversation not found in this collection.")
    return {"deleted": True}


@app.get("/api/ai/models", response_model=ModelInventory)
def list_local_models(refresh: bool = False):
    return model_manager.inventory(refresh)


@app.put("/api/ai/model", response_model=ModelInventory)
def select_local_model(req: SelectModelRequest):
    try:
        return model_manager.select(req.key)
    except InferenceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# ==========================================
# Tool 3: IndicShield Endpoints
# ==========================================

@app.post("/api/shield/scan", response_model=ShieldJobResponse)
def scan_shield_document(req: ShieldScanRequest):
    return shield_service.scan_document(
        file_id=req.fileId,
        categories=req.categories,
        custom_patterns=req.customPatterns,
    )


@app.get("/api/shield/jobs/{job_id}", response_model=ShieldJobResponse)
def get_shield_job(job_id: str):
    job = shield_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="IndicShield job not found.")
    return job


@app.post("/api/shield/jobs/{job_id}/redact", response_model=ShieldRedactResponse)
def redact_shield_job(job_id: str, req: ShieldRedactRequest):
    with shield_service.export_lock:
        return shield_service.redact_job(
            job_id=job_id,
            selected_finding_ids=req.selectedFindingIds,
            manual_terms=req.manualTerms,
            output_format=req.outputFormat,
        )


@app.get("/api/shield/jobs/{job_id}/verification", response_model=ShieldVerificationReport)
def get_shield_verification(job_id: str):
    return shield_service.get_verification(job_id)


@app.get("/api/shield/jobs/{job_id}/download")
def download_shield_output(job_id: str, kind: str = "redacted"):
    if kind not in ("redacted", "sanitized_txt", "report"):
        raise HTTPException(status_code=400, detail="Invalid download kind. Choose 'redacted', 'sanitized_txt', or 'report'.")
    with shield_service.export_lock:
        file_bytes, content_type, filename = shield_service.get_download_artifact(job_id, kind=kind)
    return FastAPIResponse(
        content=file_bytes,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@app.delete("/api/shield/jobs/{job_id}")
def delete_shield_job(job_id: str):
    with shield_service.export_lock:
        if not shield_service.delete_job(job_id):
            raise HTTPException(status_code=404, detail="IndicShield job not found.")
    return {"deleted": True, "id": job_id}


# ==========================================
# Tool 4: IndicTranslate Endpoints
# ==========================================

@app.post("/api/translate/jobs", response_model=TranslationJobResponse)
def create_translation_job(req: CreateTranslationJobRequest):
    return translation_service.create_job(
        file_ids=req.fileIds,
        source_text=req.sourceText,
        source_lang=req.sourceLanguage,
        target_lang=req.targetLanguage
    )


@app.get("/api/translate/jobs/{job_id}", response_model=TranslationJobResponse)
def get_translation_job(job_id: str):
    job = translation_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Translation job not found.")
    return job


@app.put("/api/translate/jobs/{job_id}/segments/{segment_id}", response_model=TranslationJobResponse)
def update_translation_segment(job_id: str, segment_id: str, req: UpdateSegmentRequest):
    return translation_service.update_segment(
        job_id=job_id,
        segment_id=segment_id,
        new_translated=req.translated,
        review_flag=req.reviewFlag
    )


@app.get("/api/translate/jobs/{job_id}/download")
def download_translation(job_id: str, format: str = "auto"):
    """
    Download the translated document as a file.
    format: "txt", "docx", or "auto" (uses source file ext if known, defaults to txt)
    """
    from app.services.document_builder import build_translated_document
    job = translation_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Translation job not found.")
    if job.status != "completed":
        raise HTTPException(status_code=400, detail=f"Translation job is not completed (status: {job.status}).")
    if not job.segments:
        raise HTTPException(status_code=400, detail="Translation job has no segments to download.")

    if format == "auto":
        src_ext = getattr(job, "sourceFileExt", None)
        out_format = "docx" if src_ext in (".docx", ".pdf") else "txt"
    else:
        out_format = format.lower().lstrip(".")
    if out_format not in ("txt", "docx"):
        raise HTTPException(status_code=400, detail="Unsupported export format. Choose 'auto', 'txt', or 'docx'.")

    base_name = getattr(job, "sourceFileName", None) or "translation"
    base_stem = base_name.rsplit(".", 1)[0] if "." in base_name else base_name
    lang_code = job.targetLanguage[:3].lower() if job.targetLanguage else "xx"
    out_name = safe_download_filename(f"{base_stem}-{lang_code}.{out_format}", f"translation.{out_format}")

    file_bytes, content_type = build_translated_document(
        job.segments, out_format, job.sourceLanguage, job.targetLanguage
    )
    return FastAPIResponse(
        content=file_bytes,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{out_name}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


# ==========================================
# Tool 5: Meeting Minutes Endpoints
# ==========================================

@app.post("/api/meetings/transcribe", response_model=TranscribeAudioResponse)
def transcribe_audio(req: TranscribeAudioRequest):
    return meeting_service.transcribe_audio(audio_file_id=req.audioFileId)


@app.post("/api/meetings/jobs", response_model=MeetingJobResponse)
async def create_meeting_job(req: CreateMeetingJobRequest, request: Request):
    def create(cancel=None):
        return meeting_service.create_job(
            transcript_file_ids=req.transcriptFileIds,
            audio_file_ids=req.audioFileIds,
            meeting_title=req.meetingTitle,
            raw_transcript_text=req.rawTranscriptText,
            processing_mode=req.processingMode,
            cancel=cancel,
        )
    if req.processingMode == "enhanced":
        return await run_cancellable(request, create)
    return await run_in_threadpool(create)


@app.get("/api/meetings/jobs", response_model=list[MeetingJobResponse])
def list_meeting_jobs():
    """List saved meeting drafts with their latest metadata."""
    return meeting_service.list_jobs()


@app.get("/api/meetings/jobs/latest", response_model=MeetingJobResponse)
def get_latest_meeting_job():
    job = meeting_service.get_latest_job()
    if not job:
        raise HTTPException(status_code=404, detail="No meeting jobs found.")
    return job


@app.get("/api/meetings/jobs/{job_id}", response_model=MeetingJobResponse)
def get_meeting_job(job_id: str):
    job = meeting_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Meeting job not found.")
    return job


@app.get("/api/meetings/jobs/{job_id}/download")
def download_meeting_docx(job_id: str):
    """
    Download the meeting draft as a formatted DOCX document with latest saved edits.
    """
    docx_bytes, filename = meeting_service.build_docx(job_id)
    safe_name = safe_download_filename(filename, "meeting_minutes.docx")
    return FastAPIResponse(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@app.put("/api/meetings/jobs/{job_id}/draft", response_model=MeetingJobResponse)
def update_meeting_draft(job_id: str, req: UpdateMeetingDraftRequest):
    return meeting_service.update_draft(job_id=job_id, new_draft=req.draft)


if settings.ENVIRONMENT == "production":
    app.mount("/", StaticFiles(directory=BACKEND_DIR.parent / "dist", html=True), name="frontend")
