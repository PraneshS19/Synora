# SYNORA Security Controls & Limitations

## 1. Deployment & Threat Model

- **Local-First Single-Operator Design**: SYNORA binds to `127.0.0.1` by default and stores data locally in `backend/data/synora.db`, `backend/data/uploads/`, and `backend/data/redacted/`.
- **Multi-User Isolation Disclaimer**: SYNORA does **not** implement user authentication, role-based access control (RBAC), or per-tenant encryption. It is intended for single-operator or trusted local workstation deployment; do not expose the unauthenticated backend directly to untrusted networks or multi-tenant environments without adding an authentication and authorization layer.

---

## 2. Implemented Security Controls

1. **Strict File Validation**:
   - Extension allowlists enforced per module (`rag`, `translate`, `meeting`, `change`, `shield`).
   - Magic-byte verification (`%PDF-`, `PK\x03\x04` for DOCX, `RIFF...WAVE`, `ID3`/sync frame MP3, `ftyp` M4A, UTF-8/Latin-1 text decodability).
   - Size bounds enforced (`MAX_DOC_SIZE_MB=20`, `MAX_AUDIO_SIZE_MB=200`, `MAX_PDF_PAGES=500`).
2. **ZIP / Decompression Bomb Protection (`.docx`)**:
   - Validates archive entry count (`<= 2500`), checks presence of `word/document.xml`, enforces uncompressed size ceiling (`MAX_ZIP_UNCOMPRESSED_MB=150`), and rejects archives with unsafe compression ratios (`> 120:1`).
3. **Path Traversal & Header Injection Prevention**:
   - Uploaded filenames are stripped of null bytes and directory components (`Path(filename).name`), truncated, and stored under generated UUID filenames outside static web roots.
   - `Content-Disposition` headers are sanitized via `safe_download_filename`.
4. **Cross-Module Isolation**:
   - Uploaded file records carry a `module` tag; services (`rag`, `translate`, `meeting`, `change`, `shield`) reject cross-module file ID access with HTTP `403 Forbidden`.
5. **PII Privacy in IndicShield**:
   - Original uploaded files are **never** modified in place; redactions write to separate files in `backend/data/redacted/`.
   - API responses and UI cards show masked previews (`maskedPreview`) and masked context snippets (`contextSnippet`), ensuring neighboring PII values in the same paragraph are masked before snippet extraction.
   - Error messages strip local filesystem paths via `sanitize_error_message`.
6. **CORS & HTTP Security Headers**:
   - CORS allows only configured localhost origins, explicit HTTP methods (`GET, POST, PUT, DELETE, OPTIONS`), and `allow_credentials=False`.
   - Responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: no-referrer`.
7. **Data Deletion**:
   - `DELETE /api/uploads/{file_id}`, `DELETE /api/change/jobs/{job_id}`, `DELETE /api/rag/collections/{collection_id}`, and `DELETE /api/shield/jobs/{job_id}` remove records and associated disk artifacts.

---

## 3. Documented Technical Limitations

1. **IndicShield Automated Verification Scope**:
   - Automated redaction verification reopens the exported file, extracts searchable text (plus local OCR on image-only PDF pages), checks metadata cleanliness, and re-runs pattern checks.
   - Automated verification is **not** an absolute guarantee against every form of sensitive information (e.g., handwritten notes, low-contrast scans missed by OCR, complex vector drawings, or unextracted binary OLE objects).
2. **DOCX Complex Structures**:
   - Redaction processes body paragraphs, multi-run formatted spans, hyperlinks, tables, and headers/footers, and strips core metadata and `word/comments.xml`.
   - If tracked changes (`<w:ins>`/`<w:del>`), floating text boxes (`<w:txbxContent>`), or embedded binary OLE objects are present, IndicShield warns explicitly and provides a clearly labelled sanitized plain-text (`.txt`) export.
3. **PDF Complex Structures**:
   - PyMuPDF redacts matched text streams, OCR-mapped bounding boxes (including underlying image pixels), annotations, embedded attachments, and XMP/document metadata.
   - If a selected value cannot be mapped to a PDF page coordinate (e.g., non-standard font encoding or XFA form), verification marks `passed=False`, reports `unmappedCount`, and offers the sanitized `.txt` fallback.
4. **Multilingual NER Coverage**:
   - Local Presidio + spaCy NER (`en_core_web_sm`) covers English contextual person names and locations. Documents in non-Latin Indian scripts rely on pattern rules and manual redaction term selection.
5. **Local Extractive RAG & Meeting Minutes**:
   - Default `LocalExtractiveLLMProvider` and `LocalEmbeddingProvider` operate deterministically without external LLMs; semantic paraphrasing requires enabling `EMBEDDING_PROVIDER=sentence_transformers` (e.g., `BAAI/bge-small-en-v1.5`) or an explicit local `ollama` model.
   - Whisper STT does not perform speaker diarization; meeting action owners are assigned only when explicitly identified in the transcript.
