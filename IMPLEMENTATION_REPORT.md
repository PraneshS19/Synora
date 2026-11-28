# SYNORA Implementation Report

## 1. Executive Summary

All five modules of **SYNORA** (**ChangeLens**, **Institutional RAG**, **IndicShield**, **IndicTranslate**, and **ForumNotes**) are implemented end-to-end with a FastAPI + SQLite local-first backend, React + TypeScript + Vite frontend, security hardening, automated test coverage, and zero Gemini runtime dependencies.

---

## 2. Audit Fixes to Baseline Repository

1. **Schema Synchronization (`backend/app/models/schemas.py`)**:
   - Restored missing Pydantic definitions (`TranscribeAudioRequest`, `TranscribeAudioResponse`, `CreateMeetingJobRequest.rawTranscriptText`, `MeetingJobResponse` metadata fields, `TranslationSegment` structural fields, `TranslationJobResponse` source metadata) that previously caused `pytest` collection to fail with `ImportError`.
2. **Institutional RAG (`backend/app/services/rag_service.py`, `providers/embeddings.py`, `providers/llm.py`)**:
   - Added sentence-aware long-paragraph chunking when passages exceed 800 characters without line breaks.
   - Fixed `LocalExtractiveLLMProvider` so internal `[filename | Page N]: ` prefixes no longer leak into answer prose.
   - Added lazy-cached `SentenceTransformersEmbeddingProvider` (`BAAI/bge-small-en-v1.5`, 384-dim, offline cache) alongside the default 256-dim `LocalEmbeddingProvider`, plus `OllamaLLMProvider` support and collection listing/deletion endpoints.
3. **IndicTranslate (`backend/app/providers/translation.py`, `services/translation_service.py`, `src/App.tsx`)**:
   - Added thread-safe lazy model caching (`_INDICTRANS2_CACHE`) and batch chunking (`batch_size=16`) to prevent reloading weights or exhausting 6 GB laptop VRAM.
   - Added bidirectional `Indic -> English` (`INDICTRANS2_INDIC_EN_MODEL`) and `Indic -> Indic` pivot routing alongside `English -> Indic`.
   - Replaced the static hardcoded `0.92` confidence with deterministic script/length plausibility evaluation and explicit detection of echoed source text (`confidence = 0.0`).
   - Added `English` to the frontend Target language selector in `TranslateWorkspace`.
4. **ForumNotes (`backend/app/providers/audio.py`, `services/meeting_service.py`, `src/App.tsx`)**:
   - Cached loaded Whisper models in `_WHISPER_MODEL_CACHE` keyed by `(model_size, device)`.
   - Fixed abbreviation-aware sentence splitting (`Dr.`, `Prof.`, `Mr.`, `Mrs.`, `Ms.`, `Rs.`, `No.`, etc.) so honorifics do not break speaker-action ownership extraction.
   - Fixed `MeetingWorkspace` file upload handlers to clear stale hydrated transcript text when new audio/transcript files are selected.

---

## 3. Newly Implemented Modules

### Module 01 — ChangeLens
- **Backend**: `backend/app/services/change_service.py`, `backend/app/services/change_report_builder.py`
- **Features**:
  - Supports `.pdf`, `.docx`, `.txt`, and cross-format comparisons.
  - Preserves page, heading/section, paragraph, and table-row source locations.
  - Aligns blocks via `difflib.SequenceMatcher`, pairs modified blocks using combined character ratio and word-Jaccard similarity, detects reordered/moved passages (`detectMoves`), and computes token-level word diffs (`equal`, `added`, `removed`).
  - Exports structured JSON, styled DOCX (color-coded additions, strikethrough deletions, inline diffs, summary table), and TXT reports.
- **Frontend**: `ChangeWorkspace` in `src/App.tsx` with side-by-side and unified views, category filters, similarity & word-delta summary tiles, reset control, and report downloads.

### Module 03 — IndicShield
- **Backend**: `backend/app/services/shield_detector.py`, `backend/app/services/shield_redactor.py`, `backend/app/services/shield_service.py`
- **Features**:
  - Four-layer hybrid detection:
    1. Context-aware regex patterns for Aadhaar, PAN, Indian mobile, email, passport, bank account, IFSC, payment card, DOB, student registration number, employee ID, address/PIN, personal names, and custom regex rules.
    2. Algorithmic validation: Verhoeff checksum (`verhoeff_validate`), Luhn mod-10 (`luhn_validate`), PAN entity-code & context checks, IFSC format validation, and phone normalization.
    3. Local NER via Microsoft Presidio + spaCy (`en_core_web_sm`) configured strictly offline without runtime model downloads.
    4. Overlap resolution, deduplication, deterministic risk classification, and masked previews + masked context snippets.
  - Secure redaction & verification:
    - Never alters original uploaded files.
    - TXT: right-to-left span replacement.
    - DOCX: multi-run & hyperlink XML span replacement, headers/footers/tables processing, core metadata scrubbing, `comments.xml` removal, and warnings for tracked changes/text boxes/OLE objects.
    - PDF: PyMuPDF text-stream redaction (`add_redact_annot` + `apply_redactions`), local OCR (`RapidOCR` ONNX / `Tesseract`) bounding-box + pixel redaction for scanned PDFs, annotation/attachment/metadata scrubbing, and explicit failure when terms cannot be mapped.
    - Post-redaction verification reopens the exported file, extracts text (and OCR if scanned), verifies absence of selected values, checks metadata, and generates a `ShieldVerificationReport`.
- **Frontend**: `ShieldWorkspace` in `src/App.tsx` with category checkboxes, custom pattern builder, grouped/filtered findings with masked previews, per-finding selection, manual redaction terms, verification panel, and redacted/TXT/audit JSON downloads.

---

## 4. Hardware & Laptop Optimization

- Lazy singleton model initialization for Presidio/spaCy, RapidOCR, SentenceTransformers, IndicTrans2 (`use_cache=False` compatibility fix for `transformers 4.57` + ungated `prajdabre/rotary-indictrans2-*` fallback checkpoints), and Whisper avoids startup memory spikes and repeated disk loads.
- Separated base dependencies (`backend/requirements.txt`) from optional AI model packages (`backend/requirements-ai.txt`) and added `setup.ps1`, `start.ps1`, `setup.sh`, and `start.sh` with explicit `--with-ai` / `--download-models` actions.
- Default workflows run 100% on CPU within standard 16 GB RAM limits; PyTorch-based providers support optional CUDA acceleration when CUDA PyTorch is installed and chunked batch sizes (`batch_size=16` for IndicTrans2, `32` for SentenceTransformers).
