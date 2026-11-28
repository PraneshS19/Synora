# Changelog

All notable changes to **SYNORA** for the initial `v1.0.0` release are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [1.0.0] - 2026-11-28

### Added
- **Module 01 — ChangeLens (`backend/app/services/change_service.py`, `change_report_builder.py`)**:
  - Deterministic document comparison for `.pdf`, `.docx`, `.txt`, and cross-format pairs (`PDF` vs `DOCX`, `DOCX` vs `TXT`).
  - Page, heading, paragraph, and table-row source anchors, moved-passage detection (`detectMoves`), token-level inline diffs (`equal`, `added`, `removed`), and `.docx`, `.json`, and `.txt` export builders.
- **Module 03 — IndicShield (`backend/app/services/shield_detector.py`, `shield_redactor.py`, `shield_service.py`)**:
  - Four-layer PII detection pipeline: context-aware regex patterns (including custom user rules), algorithmic validation (`verhoeff_validate`, `luhn_validate`, PAN/IFSC/mobile checks), offline Presidio + spaCy (`en_core_web_sm`) English NER, and deterministic Hindi/Tamil context rules.
  - True PDF redaction via PyMuPDF (`add_redact_annot`, `apply_redactions`, rotated pages, annotations/attachments/metadata scrub), offline scanned/hybrid PDF OCR redaction (`RapidOCR` ONNX / `Tesseract`), multi-run/hyperlink/header/table DOCX redaction (`comments.xml` & metadata scrub), and `.txt` span redaction.
  - Post-redaction verification inspecting exported text, OCR layers, raw DOCX XML/rels, and PDF `xref_stream`; HTTP `409 Conflict` gate blocking unsafe original-format exports with sanitized `.txt` fallback, plus explicit non-guarantee privacy notices in API and UI.
- **Setup, Launch & Documentation**:
  - Cross-platform bootstrap and launch scripts (`setup.ps1`, `start.ps1`, `setup.sh`, `start.sh`) and separated optional ML stack (`backend/requirements-ai.txt`).
  - Release documentation: `IMPLEMENTATION_REPORT.md`, `TEST_REPORT.md`, `SECURITY_LIMITATIONS.md`, `THIRD_PARTY_REFERENCES.md`, `THIRD_PARTY_NOTICES.md`, `CHANGELOG.md`, and `RELEASE_NOTES_v1.0.0.md`.

### Changed & Hardened
- **Schema & API Alignment (`backend/app/models/schemas.py`, `main.py`, `storage.py`)**: Synchronized missing Pydantic schemas, enforced magic-byte validation, added DOCX ZIP-bomb limits (`<= 2500` entries, `<= 150 MB`, `<= 120:1` ratio), sanitized error paths and `Content-Disposition` filenames, added HTTP security headers, and isolated per-module file IDs (`403 Forbidden`).
- **Institutional RAG (`rag_service.py`, `embeddings.py`, `llm.py`)**: Added sentence-aware long-paragraph chunking, prevented internal citation markers from leaking into answers, added lazy-cached local `SentenceTransformersEmbeddingProvider` (`BAAI/bge-small-en-v1.5`), and labeled `OllamaLLMProvider` as optional/experimental (unverified live in v1.0.0).
- **IndicTranslate (`translation.py`, `translation_service.py`)**: Added thread-safe model caching, batched inference, ungated `prajdabre/rotary-indictrans2-*` fallback checkpoints, `use_cache=False` compatibility under `transformers 4.57.6`, bidirectional `Indic -> En` & `Indic -> Indic` pivot routing, echoed-source detection (`confidence = 0.0`), and English target selection in the UI.
- **ForumNotes (`audio.py`, `meeting_service.py`, `utils.py`, `src/App.tsx`)**: Added Whisper model caching, abbreviation-aware sentence splitting (`Dr.`, `Prof.`, `Rs.`, etc.), stale transcript clearing on new file upload, and automatic Windows Registry / WinGet FFmpeg `PATH` resolution (`refresh_windows_ffmpeg_path`).

### Verified
- Full Windows 11 test suite (`69 passed, 0 skipped`), frontend production build (`tsc -b && vite build`), in-process offline socket/DNS isolation verification across all 5 modules, RAG retrieval benchmark, clean Windows checkout verification, and production browser UI QA.
- Linux shell scripts (`setup.sh`, `start.sh`) validated with `bash -n`; live Fedora Linux runtime verification remains pending.
