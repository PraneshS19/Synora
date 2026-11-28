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

1. **IndicShield Automated Verification Scope (No Absolute Guarantee)**:
   - Automated detection and redaction verification are **not** an absolute privacy guarantee. Verification reopens the exported file, extracts searchable text (plus local OCR on image-only PDF pages), checks metadata cleanliness, and re-runs pattern checks.
   - Automated checks cannot guarantee detection or removal of handwritten notes, low-contrast scans missed by OCR, complex vector drawings, or unextracted binary OLE objects. Operators must visually inspect exported files before external distribution.
   - Redacted outputs are isolated local artifacts; verified files with `passed=False` block original-format `kind=redacted` downloads (`409 Conflict`) and direct users to sanitized `.txt` exports.
2. **DOCX Complex Structures**:
   - Redaction processes body paragraphs, multi-run formatted spans, hyperlinks, tables, and headers/footers, and strips core metadata and `word/comments.xml`.
   - If tracked changes (`<w:ins>`/`<w:del>`), floating text boxes (`<w:txbxContent>`), hidden text (`<w:vanish/>`), or embedded binary OLE objects cause any selected sensitive string to remain in raw DOCX XML, verification fails (`passed=False`), original-format `kind=redacted` export is rejected with HTTP `409 Conflict`, and the user is directed to the sanitized `.txt` export (`kind=sanitized_txt`).
   - Hyperlink relationship targets in `word/_rels/*.rels` are also scrubbed for matching sensitive values.
3. **PDF Complex Structures**:
   - PyMuPDF redacts matched text streams, rotated-page rects, OCR-mapped bounding boxes (including underlying image pixels on scanned and hybrid text+image PDFs), annotations, embedded attachments, and XMP/document metadata, saving with `garbage=4, deflate=True, clean=True`.
   - Verification inspects extracted text, OCR layers, and decompressed PDF object streams (`xref_stream`). If any selected value cannot be mapped or survives, `passed=False`, original-format `kind=redacted` download is rejected with HTTP `409 Conflict`, and the sanitized `.txt` fallback is provided.
   - Any findings deselected by the reviewer (such as `checksum_invalid` Aadhaar candidates) are explicitly flagged in `verification.warnings`.
4. **Multilingual NER Coverage**:
   - Empirical evaluation confirmed that neither `en_core_web_sm` nor `xx_ent_wiki_sm` provides reliable Hindi or Tamil contextual NER (`xx_ent_wiki_sm` returned zero entities on Tamil and mislabeled Hindi names). Therefore, local Presidio + spaCy NER (`en_core_web_sm`) is scoped to English text, while Hindi and Tamil documents use deterministic pattern/checksum rules (`AADHAAR`, `PAN`, `IFSC`, `INDIAN_MOBILE`, `EMAIL`, `BANK_ACCOUNT`) and explicit Unicode context-label rules (`नाम:`, `पता:`, `பெயர்:`, `முகவரி:`).
5. **Local Extractive RAG, Experimental Ollama & Meeting Minutes**:
   - Default `LocalExtractiveLLMProvider` and `LocalEmbeddingProvider` operate deterministically without external LLMs; semantic paraphrasing requires enabling `EMBEDDING_PROVIDER=sentence_transformers` (e.g., `BAAI/bge-small-en-v1.5`) or an optional local LLM.
   - `LLM_PROVIDER=ollama` (`OllamaLLMProvider`) is disabled by default and marked **experimental / unverified live** in v1.0.0 because no live Ollama server was running during release verification.
   - Whisper STT does not perform speaker diarization; meeting action owners are assigned only when explicitly identified in the transcript.
6. **Offline Isolation Verification Scope**:
   - Automated offline release tests enforce `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and in-process hooks on `socket.create_connection`, `socket.socket.connect`, `socket.getaddrinfo`, and `socket.gethostbyname` blocking all non-loopback targets. OS-level firewall/airgap isolation (`unshare -rn` / disconnected NIC) was not executed in this workstation verification run.
7. **Platform Verification Scope**:
   - Runtime verification (clean install, live AI execution, production browser QA, and full 69-test suite) was executed on **Windows 11 (`x86_64`)**. Linux shell scripts (`setup.sh` / `start.sh`) passed `bash -n` syntax validation; live **Fedora Linux** runtime execution remains pending.
