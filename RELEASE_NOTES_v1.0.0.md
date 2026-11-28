# SYNORA v1.0.0 Release Notes

**Candidate:** `feature/complete-synora`. See the [independent release verdict](FINAL_INDEPENDENT_AUDIT.md).

**Scope:** Local-first institutional document intelligence platform (5 modules, FastAPI + SQLite backend, React + TypeScript + Vite frontend). Zero Gemini APIs, SDKs, or mandatory cloud dependencies.

---

## Core Modules Included

1. **01 — ChangeLens**: Deterministic comparison across `.pdf`, `.docx`, and `.txt` (including cross-format `PDF` $\leftrightarrow$ `DOCX` $\leftrightarrow$ `TXT`) with page, heading, paragraph, and table-row source anchors, moved-passage detection, word-level inline diffs, and styled `.docx`, `.json`, and `.txt` report exports.
2. **02 — Institutional RAG**: Private document collection indexing and grounded Q&A using 256-dim local hashing (`local`, default) or optional offline 384-dim semantic embeddings (`BAAI/bge-small-en-v1.5`), clickable page/section citations, and strict refusal when evidence is insufficient.
3. **03 — IndicShield**: Four-layer hybrid PII detection, review, and isolated redaction (`.pdf`, `.docx`, `.txt`) combining regex + Verhoeff/Luhn/PAN/IFSC validators, offline Presidio + spaCy (`en_core_web_sm`) English NER, Hindi/Tamil deterministic context rules, and offline `RapidOCR` ONNX / `Tesseract` scanned-PDF OCR + pixel redaction. Includes post-redaction verification and HTTP `409` gating on unsafe original-format exports with sanitized `.txt` fallback.
4. **04 — IndicTranslate**: Human-in-the-loop document translation supporting bidirectional `En <-> Indic` and `Indic -> Indic` pivot translation via cached local `prajdabre/rotary-indictrans2-*` weights, echoed-source confidence guards, editable segment review, and layout-preserving `.docx` export.
5. **05 — ForumNotes**: Local speech-to-text transcription (`.mp3`, `.wav`, `.m4a` via OpenAI Whisper + FFmpeg) and transcript-grounded meeting minutes synthesis with timestamped topics, formal decisions, explicit-only action-item ownership, persistent SQLite drafts, and `.docx` export.

---

## Setup & Launch Instructions

### Windows 10 / 11 (Verified Environment)
```powershell
git clone https://github.com/PraneshS19/Synora.git
cd Synora

# Base local installation (ChangeLens, RAG local, IndicShield, transcript ForumNotes):
.\setup.ps1

# Optional AI installation (IndicTrans2, BGE-Small, Whisper + WinGet FFmpeg):
winget install Gyan.FFmpeg
.\setup.ps1 -WithAI -DownloadModels

# Launch backend (http://127.0.0.1:8000) and frontend (http://localhost:5173):
.\start.ps1
```

### Linux (Fedora / Ubuntu — Runtime Verification Pending)
```bash
sudo dnf install ffmpeg   # Fedora (or: sudo apt install ffmpeg on Ubuntu)
chmod +x setup.sh start.sh
./setup.sh --with-ai --download-models
./start.sh
```

---

## Verified Functionality Summary (Windows 11)

* **Full Backend Test Suite**: `69 passed, 0 skipped, 4 warnings in 191.06s` (including live 5-direction IndicTrans2 translation, live Whisper + FFmpeg transcription across `.wav`/`.mp3`/`.m4a`, deep ChangeLens & IndicShield security suites, offline `BAAI/bge-small-en-v1.5` RAG, and strict in-process socket/DNS offline execution tests).
* **Clean-Checkout Verification**: Fresh clone + `.\setup.ps1` + `npm run build` + base `pytest` passed **61/61 tests (0 skipped)** in `41.45s` with automatic `en_core_web_sm` install and WinGet FFmpeg resolution.
* **Production Frontend Build**: `tsc -b && vite build` passed with 0 errors (`dist/index.html`, CSS `45.16 kB`, JS `296.66 kB` in `200ms`).
* **Production Browser QA**: Verified all 5 workspaces against live offline backend with 0 console errors and 0 horizontal overflow across Desktop (`1440x900`), Tablet (`768x1024`), and Mobile (`390x844`).

---

## Known Limitations & Licensing Notices

* **IndicShield Privacy Caveat**: Automated PII detection, OCR, and redaction verification inspect supported text, OCR layers, and metadata only and are **not** an absolute privacy guarantee (e.g., handwritten notes, low-contrast scans, complex vector drawings, or unextracted binary OLE objects). Always inspect exported files visually before external distribution.
* **Optional Experimental LLM**: `LLM_PROVIDER=ollama` is disabled by default and **not verified against a live Ollama daemon** in `v1.0.0` (`/api/health` reports `ollamaVerifiedLive: false`).
* **Offline Test Scope**: Offline verification enforced in-process non-loopback hooks (`socket.create_connection`, `socket.socket.connect`, `socket.getaddrinfo`, `socket.gethostbyname`) plus `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`; OS-level firewall/airgap isolation was not run on this workstation.
* **Platform Verification Scope**: Runtime verification ran on Windows 11. Linux shell scripts (`setup.sh`, `start.sh`) passed syntax validation (`bash -n`), while **Fedora Linux runtime verification remains pending**.
* **Licensing & PyMuPDF (`AGPL-3.0`)**: The upstream repository currently omits a project-wide `LICENSE` file (`"private": true` in `package.json`). Because `pymupdf` (`v2.2`) is dual-licensed under **GNU AGPL-3.0 / Artifex Commercial**, review [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and [`THIRD_PARTY_REFERENCES.md`](THIRD_PARTY_REFERENCES.md) before public binary redistribution or network hosting.
