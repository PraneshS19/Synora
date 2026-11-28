# SYNORA

SYNORA is an institutional document intelligence platform engineered for universities, administrative bodies, and organizations requiring private, verifiable document processing. It pairs a React + TypeScript frontend with a Python + FastAPI backend.

The platform is designed around local-first execution: all core workflows—vector search, evidence synthesis, multilingual translation, audio transcription, and minutes drafting—operate completely on your machine without external cloud APIs, usage fees, or data leaks.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Technology and Architecture](#2-technology-and-architecture)
3. [Prerequisites](#3-prerequisites)
4. [Installation from a Fresh Clone](#4-installation-from-a-fresh-clone)
5. [Model and Dependency Setup](#5-model-and-dependency-setup)
6. [How to Use Each Module](#6-how-to-use-each-module)
7. [Configuration](#7-configuration)
8. [Data, Privacy, and Persistence](#8-data-privacy-and-persistence)
9. [Tests and Production Build](#9-tests-and-production-build)
10. [Troubleshooting](#10-troubleshooting)
11. [Repository Hygiene and Contribution Handoff](#11-repository-hygiene-and-contribution-handoff)

---

## 1. Project Overview

### Implemented Modules

* **01 — ChangeLens** *(Implemented)*:
  Deterministic document version comparison and change-tracking engine for `.pdf`, `.docx`, and `.txt` (including cross-format comparisons). Preserves page, heading, paragraph, and table-row references, detects moved passages, computes word-level inline diffs, and exports styled DOCX, JSON, and TXT comparison reports.
* **02 — Institutional RAG** *(Implemented)*:
  Document-grounded question answering over private collections. Parses PDFs, DOCX, and TXT files, indexes passages with local subword hashing embeddings (`local`, 256-dim) or optional local `sentence-transformers` (`BAAI/bge-small-en-v1.5`, 384-dim), and retrieves citations with exact file names, page numbers, and section titles. If evidence is missing, it explicitly reports insufficient evidence rather than inventing facts.
* **03 — IndicShield** *(Implemented)*:
  Local PII detection, review, and redaction for Indian institutional documents (`.pdf`, `.docx`, `.txt`). Combines context-aware patterns, Verhoeff/Luhn/PAN/IFSC validation, local Presidio + spaCy (`en_core_web_sm`) NER, and local OCR (`RapidOCR` ONNX / `Tesseract`) for scanned PDFs. Applies true PDF redaction via PyMuPDF, multi-run DOCX redaction, TXT sanitization, metadata scrubbing, and post-redaction verification.
* **04 — IndicTranslate** *(Implemented)*:
  Reviewable document translation between English and Indian languages (Tamil, Hindi, Telugu, Kannada, Malayalam, Bengali, Marathi). Supports DOCX, PDF, and TXT upload, segment review/editing, structured DOCX reconstruction, and local AI4Bharat IndicTrans2 integration (`En -> Indic`, `Indic -> En`, and `Indic -> Indic` pivot).
* **05 — ForumNotes** *(Implemented)*:
  Speech-to-text transcription and structured meeting minutes synthesis. Transcribes MP3, WAV, and M4A recordings locally using OpenAI Whisper with segment timestamps, provides an interactive transcript editor, persists drafts in SQLite, supports draft reopening, and exports formatted institutional DOCX records.

---

## 2. Technology and Architecture

### System Stack

| Layer | Technologies | Notes |
| :--- | :--- | :--- |
| **Frontend** | React 19, TypeScript 7.0, Vite 8.3 | Hash-based routing, dark theme UI, zero UI component libraries |
| **Backend** | Python 3.11–3.13, FastAPI, Uvicorn | Asynchronous REST API with CORS middleware and security headers |
| **Data Validation** | Pydantic v2, Python-Multipart | Strict schema enforcement, magic-byte validation, and DOCX ZIP-bomb guards |
| **Document Processing** | PyPDF 7.x, Python-Docx 1.2+, PyMuPDF 2.2 | Multi-format extraction, ChangeLens structural diffing, and true PDF/DOCX redaction *(PyMuPDF is AGPL-3.0)* |
| **PII & OCR** | Presidio Analyzer, spaCy (`en_core_web_sm`), RapidOCR / Tesseract | Hybrid regex + Verhoeff/Luhn validation + local NER + offline scanned-PDF OCR |
| **Local Vector Search** | Scikit-Learn 1.4+, NumPy 1.26+ | Normalized character n-gram hashing (256-dim) or optional `sentence-transformers` (384-dim) |
| **Local Neural MT** | AI4Bharat IndicTrans2, PyTorch, Transformers | Optional local neural translation (`En <-> Indic`, lazy-cached) |
| **Local Audio STT** | OpenAI Whisper, FFmpeg | Local speech-to-text with segment timestamp preservation |
| **Database & Storage** | SQLite 3, Local File Storage | Stored in `backend/data/synora.db`, `backend/data/uploads/`, and `backend/data/redacted/` |

### Architecture and Request Flow

```
                      +---------------------------------------+
                      |         React + Vite Frontend         |
                      |        http://localhost:5173          |
                      +-------------------+-------------------+
                                          |
                                    /api/* proxy
                                          v
                      +---------------------------------------+
                      |          FastAPI Backend API          |
                      |        http://127.0.0.1:8000          |
                      +-------------------+-------------------+
                                          |
         +--------------------------------+--------------------------------+
         |                                |                                |
         v                                v                                v
+------------------+             +------------------+             +------------------+
| Institutional    |             | IndicTranslate   |             | ForumNotes       |
| RAG Service      |             | Service          |             | Service          |
+--------+---------+             +--------+---------+             +--------+---------+
         |                                |                                |
         | Scikit Hashing                 | IndicTrans2 (Torch)            | Whisper + FFmpeg
         | Extractive Synthesizer         | DOCX Layout Builder            | DOCX Report Builder
         v                                v                                v
+------------------------------------------------------------------------------------+
|                         Local Persistence & Storage                                |
|   - SQLite: backend/data/synora.db (Collections, Chunks, Jobs, Drafts)             |
|   - Disk:   backend/data/uploads/  (Private raw documents and audio recordings)     |
+------------------------------------------------------------------------------------+
```

### Local Runtime Guarantee

All default providers execute 100% offline on your machine. At runtime, SYNORA makes no external outbound network calls or API requests. No account keys or subscriptions are required.

---

## 3. Prerequisites

### Operating System
* **Windows 10 / 11** *(verified runtime & clean-checkout environment)*
* **Fedora Linux / Ubuntu / Debian** *(shell setup & launch scripts `setup.sh` / `start.sh` validated via `bash -n`; live Fedora Linux runtime verification is **pending**)*
* **macOS** *(unsupported by dedicated setup scripts; manual setup possible via Python + npm + FFmpeg)*

### Runtimes and Compilers
* **Python**: `3.11`–`3.13`. The independent Windows audit used Python `3.11.0`.
* **Node.js**: `20.19+` in the Node 20 series or `22.12+`, with npm. The independent audit used Node `24.11.0` and npm `11.6.1`.

### System Tools: FFmpeg (Required for Audio Processing)
FFmpeg is required by OpenAI Whisper and the backend audio decodability validator to decode `.mp3`, `.wav`, and `.m4a` files.

#### Windows Installation via WinGet:
```powershell
winget install Gyan.FFmpeg
```

#### Windows Verification:
Close and reopen your terminal, then run:
```powershell
ffmpeg -version
```
If `ffmpeg` is not recognized, add the directory containing `ffmpeg.exe` (typically under `AppData\Local\Microsoft\WinGet\Packages\...` or `C:\Program Files\ffmpeg\bin`) to your Windows User or System `PATH` environment variable.

#### Linux Installation:
```bash
sudo apt update && sudo apt install -y ffmpeg
```

#### macOS Installation:
```bash
brew install ffmpeg
```

### Hardware Considerations
* **Base Platform (ChangeLens, RAG Local, IndicShield, Transcript ForumNotes)**: Runs on standard CPU hardware with at least 4 GB of system RAM.
* **AI4Bharat IndicTrans2 / Rotary IndicTrans2 (Optional Neural MT)**: Requires ~816 MB disk space per `dist-200M` checkpoint (~1.6 GB total for bidirectional `En->Indic` + `Indic->En`, or ~4 GB for `1B`). Tested on CPU; optional CUDA supported via GPU PyTorch.
* **BAAI/bge-small-en-v1.5 (Optional RAG Embeddings)**: ~128 MB disk cache, 384-dim vectors.
* **OpenAI Whisper (Optional Audio STT)**: The default `base` model uses ~139 MB disk cache (~1 GB RAM). Automatically uses NVIDIA CUDA if available (`WHISPER_DEVICE=auto`), and falls back cleanly to CPU if CUDA is absent.

---

## 4. Installation from a Fresh Clone

### Quick Setup & Launch Scripts (Windows & Linux)

Convenient setup and launch scripts are provided at the repository root:

- **Windows (PowerShell)**:
  ```powershell
  # Base offline installation (ChangeLens, RAG local, IndicShield, ForumNotes transcripts)
  .\setup.ps1

  # Full installation including optional AI packages (PyTorch, Transformers, Whisper, IndicTransToolkit)
  # and explicit offline model weight caching (no HuggingFace account required)
  .\setup.ps1 -WithAI -DownloadModels

  # Start both FastAPI backend (127.0.0.1:8000) and Vite frontend (localhost:5173)
  .\start.ps1
  ```
- **Linux (Fedora / Ubuntu)**:
  ```bash
  bash setup.sh                  # Base setup
  bash setup.sh --with-ai --download-models   # Optional AI packages + cached weights
  bash start.sh
  ```

> **Note for NVIDIA RTX GPUs (e.g., RTX 4050)**: `backend/requirements-ai.txt` installs standard PyTorch from PyPI (CPU on Windows). For CUDA acceleration on Windows, install CUDA PyTorch into `backend\.venv` using `pip install torch --index-url https://download.pytorch.org/whl/cu124`.

### Windows (PowerShell)

Open **two separate PowerShell terminals** to run the backend and frontend simultaneously.

#### Terminal 1: Backend Setup & Server

```powershell
# 1. Clone the repository and navigate into the project
git clone https://github.com/PraneshS19/Synora.git
cd Synora\backend

# 2. Create and activate a Python virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install backend dependencies
pip install -r requirements.txt

# 4. Initialize the environment file from template
Copy-Item .env.example .env

# 5. Start the backend service
python run.py
```

The backend starts at `http://127.0.0.1:8000`. You should see:
```text
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     Application startup complete.
```

#### Terminal 2: Frontend Setup & Dev Server

```powershell
# 1. Navigate to the root folder of the project
cd synora

# 2. Install Node dependencies
npm ci

# 3. Start the Vite development server
npm run dev
```

The frontend will report:
```text
  VITE v8.3.4  ready in 180 ms

  ➜  Local:   http://localhost:5173/
```

#### Open the Application
Open your browser and navigate to:
```text
http://localhost:5173
```
Vite automatically proxies backend requests from `http://localhost:5173/api/*` to `http://127.0.0.1:8000/api/*`.

To stop either server, press `Ctrl + C` in its respective terminal window.

---

### Linux / macOS (Bash / Zsh)

#### Terminal 1: Backend
```bash
cd synora/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python3 run.py
```

#### Terminal 2: Frontend
```bash
cd synora
npm ci
npm run dev
```

---

## 5. Model and Dependency Setup

### 1. Institutional RAG
* **Model**: Built-in `LocalEmbeddingProvider` using scikit-learn `HashingVectorizer(n_features=256)` and `LocalExtractiveLLMProvider`.
* **Downloads**: Zero external weight downloads required. Fully operational immediately upon installing `requirements.txt`.
* **Licensing**: Built on BSD-licensed scikit-learn and NumPy.

### 2. IndicTranslate (AI4Bharat IndicTrans2)
* **Models (Ungated, No Account Required)**: `prajdabre/rotary-indictrans2-en-indic-dist-200M` (English to Indic) and `prajdabre/rotary-indictrans2-indic-en-dist-200M` (Indic to English), or official `ai4bharat/indictrans2-*` checkpoints if authenticated on Hugging Face.
* **License**: MIT / CC-BY 4.0.
* **Dependencies**: Listed in `backend/requirements-ai.txt` (`torch`, `transformers>=4.44.0,<5.0.0`, `huggingface-hub<1.0`, `sentencepiece`, `accelerate`, `einops`, `cython`, and `IndicTransToolkit`).
* **Weight Download**: The backend **never** auto-downloads weights on startup. Run `.\setup.ps1 -WithAI -DownloadModels` (or `./setup.sh --with-ai --download-models`) or pre-download explicitly via `huggingface_hub.snapshot_download(...)`.
* **Configuration**: Set in `backend/.env`:
  ```env
  TRANSLATION_PROVIDER=indictrans2
  INDICTRANS2_EN_INDIC_MODEL=prajdabre/rotary-indictrans2-en-indic-dist-200M
  INDICTRANS2_INDIC_EN_MODEL=prajdabre/rotary-indictrans2-indic-en-dist-200M
  ```
* **Verification**: Run the smoke test:
  ```powershell
  .\backend\.venv\Scripts\python -m pytest backend/tests/test_live_providers.py -k test_live_indictrans2_smoke_test -v
  ```

### 3. ForumNotes (OpenAI Whisper)
* **Model**: OpenAI Whisper (`base`, `tiny`, `small`, `medium`, or `large-v3`).
* **License**: MIT.
* **Dependencies**:
  ```powershell
  pip install openai-whisper
  ```
* **Weight Download**: Whisper lazily downloads the model weights on the first transcription request to `~/.cache/whisper`. It does not download weights at server boot.
* **Configuration**: Set in `backend/.env`:
  ```env
  AUDIO_PROVIDER=whisper
  WHISPER_MODEL_SIZE=base
  WHISPER_DEVICE=auto
  ```
* **Verification**: Ensure FFmpeg is on PATH and run:
  ```powershell
  pytest backend/tests/test_live_providers.py -k test_live_whisper_audio_smoke_test
  ```

---

## 6. How to Use Each Module

### 01 — ChangeLens
1. Select an earlier version and a revised version of a document (`.pdf`, `.docx`, `.txt` up to 20 MB).
2. Configure optional whitespace normalization and moved-passage detection, then click **Compare versions**.
3. Inspect the similarity summary, word delta, side-by-side or unified inline diffs (added in green, removed in red, modified in amber, moved in blue), and category filters.
4. Download the comparison report as **DOCX**, **JSON**, or **TXT**.

### 02 — Institutional RAG
1. In the workspace, enter a **Collection Title** (e.g. `Admissions Regulations 2026`).
2. Upload one or more source documents (`.pdf`, `.docx`, `.txt`).
3. Click **Ask collection** (uploads and indexes passages into SQLite if not yet indexed).
4. Inspect the grounded answer alongside clickable passage citations (document filename, page number, and section header).
5. **No-Evidence Handling**: If the inquiry cannot be substantiated by the uploaded texts, the system returns `evidenceFound: false` with `"No sufficient evidence was found in the private collection to answer this question."` and zero citations.

### 03 — IndicShield
1. Upload a private document (`.pdf`, `.docx`, `.txt` up to 20 MB).
2. Select detection categories (Aadhaar, PAN, Indian Mobile, Email, Passport, Bank Account, IFSC, Card Number, Personal Name, Address, DOB, Student Reg No., Employee ID, or Custom Rule) and click **Inspect content**.
3. Review findings with masked previews, risk badges, validation statuses, and source locations. Select or deselect findings and optionally enter manual redaction terms.
4. Click **Apply redaction & verify**. Inspect the post-redaction verification report and download the redacted document, sanitized `.txt` fallback, or JSON audit report. The original uploaded file is never modified.

### 04 — IndicTranslate
1. Select the **Source Language** (English, Tamil, Hindi, Telugu, Kannada, Malayalam).
2. Select the **Target Language** (Tamil, Hindi, Telugu, Kannada, Malayalam, Bengali, Marathi, English).
   * *Note: The system rejects identical source and target selections or unsupported pairs.*
3. Upload a document (`.docx` or `.txt`) or enter text in the editor.
4. Click **Translate document** (or **Generate draft**).
5. Review each segment side-by-side in the human-in-the-loop review table. Edit any translated segment directly in the text field.
6. Click **Download translated document**.
   * For DOCX files, headings, lists, tables, and pagination structures are preserved in the downloaded file (`<title>-<target>.docx`).
   * For TXT files, original line breaks and paragraph spacing are retained.

### 05 — ForumNotes
1. Choose your input:
   * **Audio**: Upload an audio file (`.mp3`, `.wav`, `.m4a` up to 200 MB).
   * **Transcript**: Upload a pre-existing transcript (`.txt`, `.docx`, `.pdf`, `.vtt`, `.srt` up to 20 MB).
2. For audio, click **Transcribe audio recording**. Whisper transcribes the recording locally, generating timestamped segments (`[MM:SS - MM:SS]`).
3. **Review & Edit Transcript**: Inspect the timestamped dialogue in the editable textarea. Refine technical terms, speaker names, or dialogue.
4. Click **Generate draft minutes** (or **Regenerate minutes from edited transcript**).
5. The generated draft renders:
   * **Title & Executive Summary**
   * **Discussion Topics** (with timestamps)
   * **Formal Decisions Table** (with status: `agreed` or `pending`)
   * **Action Items Table** (with task, owner, deadline, and uncertainty status)
   * **Reviewable Uncertainties Box**
6. **Action-Owner Extraction**:
   * Recognizes speaker commitments following the pattern: `Speaker, I will [action] by [deadline]` (e.g., `Maya, I will send the room layout by Friday.`).
   * *Limitation*: Whisper does not perform speaker diarization. Names are assigned as owners only when explicitly identified before a commitment; otherwise, owners are left blank for human review.
7. Click **Save draft edits** to persist changes to SQLite.
8. Switch to the **Saved Drafts** tab to browse past meetings, view metrics (topics, decisions, action items), and click **Reopen & Edit** on any draft.
9. Click **⬇ Download formatted DOCX** to export an institutional record with tables, badges, and 1-inch margins.

* **Privacy Notice (IndicShield)**: Automated PII detection, OCR extraction, and post-redaction verification are **not** an absolute privacy guarantee (they inspect supported text, OCR layers, and metadata only). Always inspect exported documents visually before external distribution.
* **Optional Experimental Providers**: `LLM_PROVIDER=ollama` is disabled by default and marked **experimental / unverified live** in v1.0.0.
* **Linux & macOS Note**: `setup.sh` and `start.sh` passed syntax validation (`bash -n`), while live **Fedora Linux** execution remains pending hardware verification.

---

## 7. Configuration

All configuration is loaded from environment variables and managed in `backend/.env`. A complete template is provided in `backend/.env.example`.

| Variable | Default Value | Description |
| :--- | :--- | :--- |
| `HOST` | `127.0.0.1` | Local IP address for the FastAPI backend |
| `PORT` | `8000` | Port for the FastAPI backend service |
| `ENVIRONMENT` | `development` | Deployment environment mode |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins (comma-separated) |
| `UPLOAD_DIR` | `./data/uploads` | Path to private uploaded file directory |
| `REDACTED_DIR` | `./data/redacted` | Path to isolated IndicShield redacted exports |
| `DATABASE_PATH` | `./data/synora.db` | Path to the SQLite database file |
| `MAX_DOC_SIZE_MB` | `20` | Maximum allowed document size (in MB) |
| `MAX_AUDIO_SIZE_MB` | `200` | Maximum allowed audio recording size (in MB) |
| `MAX_PDF_PAGES` | `500` | Maximum PDF page limit per document |
| `MAX_ZIP_UNCOMPRESSED_MB` | `150` | Maximum uncompressed DOCX archive size (ZIP-bomb ceiling) |
| `EMBEDDING_PROVIDER` | `local` | Vector provider: `local` (256-dim hashing) or `sentence_transformers` |
| `SENTENCE_TRANSFORMER_MODEL` | `BAAI/bge-small-en-v1.5` | Local semantic embedding model when `sentence_transformers` is active |
| `LLM_PROVIDER` | `local` | Synthesizer: `local` (default extractive), `ollama` *(optional/unverified live)*, or `openai` *(optional)* |
| `TRANSLATION_PROVIDER` | `local` | Translation engine: `local` (manual review), `indictrans2`, or `none` |
| `AUDIO_PROVIDER` | `none` | Audio engine: `whisper` (local Whisper STT) or `none` |
| `SHIELD_NER_PROVIDER` | `auto` | Local Presidio + spaCy `en_core_web_sm` NER (`auto` or `none`) |
| `SHIELD_OCR_PROVIDER` | `auto` | Scanned PDF OCR engine (`auto`, `tesseract`, `rapidocr`, or `none`) |
| `INDICTRANS2_EN_INDIC_MODEL` | `prajdabre/rotary-indictrans2-en-indic-dist-200M` | Pinned Hugging Face checkpoint for English to Indic |
| `INDICTRANS2_INDIC_EN_MODEL` | `prajdabre/rotary-indictrans2-indic-en-dist-200M` | Pinned Hugging Face checkpoint for Indic to English |
| `WHISPER_MODEL_SIZE` | `base` | Whisper model: `tiny`, `base`, `small`, `medium`, `large-v3` |
| `WHISPER_DEVICE` | `auto` | Whisper device: `auto` (detects CUDA, falls back to CPU), `cuda`, `cpu` |
| `MAX_AUDIO_MINUTES` | `180` | Maximum audio duration in minutes (default 3 hours) |

> **Important**: Never commit `backend/.env` to source control. It is ignored by `.gitignore`.

---

## 8. Data, Privacy, and Persistence

### Storage Locations
* **SQLite Database**: `backend/data/synora.db`
  Stores collection metadata, vector chunk representations, translation jobs, and meeting draft revisions.
* **Uploaded Files**: `backend/data/uploads/`
  Uploaded files are assigned UUID filenames and stored privately on disk. Files are never served as public web assets.
* **Model Cache**:
  * HuggingFace models: `~/.cache/huggingface/hub/`
  * Whisper models: `~/.cache/whisper/`

### Privacy and Isolation
* All processing occurs within the user's local operating environment.
* Data from one collection or meeting is isolated and never leaks into other jobs.
* No data is transmitted externally unless an optional third-party API key (such as OpenAI) is explicitly configured.

### Backup Instructions
To back up all collections, translation jobs, and saved meeting minutes:
1. Make a copy of `backend/data/synora.db`.
2. Make a copy of `backend/data/uploads/`.
3. To restore on a new machine, place these files in the corresponding `backend/data/` directory before starting the backend. Never overwrite a database without keeping a backup.

---

## 9. Tests and Production Build

### Automated Test Suites

The backend test suite verifies upload validation, magic bytes verification, empty/corrupt file rejection, audio formats, Whisper setup handling, timestamped parsing, minutes regeneration, saved draft reopening, DOCX layouts, and rejection of unsupported cloud providers.

#### Run Full Backend Test Suite:
```powershell
# From backend/ (with FFmpeg on PATH and AI stack installed):
.\.venv\Scripts\python.exe -m pytest -v
```
See [the independent audit](FINAL_INDEPENDENT_AUDIT.md) for the collected, passed, failed, and skipped counts.

#### Run Base-Only Tests (without optional AI packages or FFmpeg):
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_api.py tests/test_changelens.py tests/test_indicshield.py tests/test_security_and_regressions.py -v
```
The live audio smoke test depends on FFmpeg availability.

### Frontend Production Build

Verifies TypeScript type safety, module bundling, and CSS asset generation:
```powershell
npm run build
```
To serve `dist/` and `/api` together on Windows, run these commands from the repository root.

```powershell
npm.cmd ci
npm.cmd run build
$env:ENVIRONMENT = 'production'
.\backend\.venv\Scripts\python.exe .\backend\run.py
```

Open `http://127.0.0.1:8000/`. For a separate Vite preview, run the backend normally and use `npm.cmd run preview` at `http://localhost:4173/`. If an older `backend/.env` overrides `CORS_ORIGINS`, add the preview origin to its list before using preview.

See [`TEST_REPORT.md`](TEST_REPORT.md), [`IMPLEMENTATION_REPORT.md`](IMPLEMENTATION_REPORT.md), [`SECURITY_LIMITATIONS.md`](SECURITY_LIMITATIONS.md), [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md), and [`CHANGELOG.md`](CHANGELOG.md) for detailed release documentation.

---

## 10. Troubleshooting

### 1. `502 Bad Gateway` in Browser
* **Cause**: The Vite frontend cannot reach the FastAPI backend at `http://127.0.0.1:8000`.
* **Fix**: Ensure Terminal 1 is running `python run.py`. Verify backend liveness by visiting `http://127.0.0.1:8000/api/health` directly in your browser.

### 2. `ModuleNotFoundError: No module named 'app'`
* **Cause**: Running Python from outside the `backend` folder or with an inactive virtual environment.
* **Fix**: Navigate to `synora/backend`, activate `.venv` (`.\.venv\Scripts\Activate.ps1` on Windows or `source .venv/bin/activate` on Linux/macOS), and execute `python run.py`.

### 3. `Whisper speech-to-text requires 'ffmpeg' installed on system PATH`
* **Cause**: FFmpeg is not installed or the current terminal session has not refreshed its environment variables.
* **Fix**: Run `winget install Gyan.FFmpeg` on Windows (or `sudo apt install ffmpeg` on Linux). Close and reopen all PowerShell windows, then verify with `ffmpeg -version`.

### 4. `IndicTrans2 model weights for '...' are not present in local HuggingFace cache`
* **Cause**: `TRANSLATION_PROVIDER=indictrans2` was set without downloading model weights, or `ai4bharat/*` returned HTTP 403 without Hugging Face credentials.
* **Fix**: Run `.\setup.ps1 -WithAI -DownloadModels` (or `./setup.sh --with-ai --download-models`) to cache the ungated `prajdabre/rotary-indictrans2-en-indic-dist-200M` and `prajdabre/rotary-indictrans2-indic-en-dist-200M` weights locally, or switch back to `TRANSLATION_PROVIDER=local` in `backend/.env`.

### 5. `CUDA out of memory` / Memory Error during Transcription
* **Cause**: The selected Whisper model size exceeds available GPU VRAM.
* **Fix**: In `backend/.env`, set `WHISPER_MODEL_SIZE=tiny` or force CPU execution with `WHISPER_DEVICE=cpu`.

### 6. Port Conflicts (`Address already in use: 8000` or `5173`)
* **Fix**:
  * For backend: Change `PORT=8001` in `backend/.env` and update the proxy target in `vite.config.ts`.
  * For frontend: Vite exits when the configured port is occupied. Stop the conflicting service or configure a different port and its corresponding backend origin.

---

## 11. Repository Hygiene and Contribution Handoff

### Git Exclusions (`.gitignore`)
The repository explicitly ignores local development artifacts, dependencies, and private data:
* `node_modules/` and `dist/`
* `backend/.venv/`
* `backend/.env`
* `backend/data/synora.db` and SQLite journal files
* `backend/data/uploads/*` (except `.gitkeep`)
* `__pycache__/` and `*.pyc`
* `.pytest_cache/`

### Contribution Checklist
* When sharing or contributing to this repository, ensure `.env`, SQLite databases, audio files, and user documents are not committed.
* Run `npm run build` and `pytest backend/tests/test_api.py` before submitting changes to ensure all automated checks pass.
