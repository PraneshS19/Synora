# SYNORA

SYNORA is a local-first document intelligence application for institutional records. A React interface connects to FastAPI for document comparison, grounded questions, sensitive-information review, translation, and meeting documentation.

## Features

| Workspace | Supported processing |
| --- | --- |
| ChangeLens | Compare TXT, DOCX, and searchable PDF files, including cross-format inputs. Review added, removed, modified, and moved text with source locations. Export JSON, TXT, or DOCX reports. |
| Institutional RAG | Index private collections using local hashing or BGE-small embeddings. Ask questions and inspect supporting excerpts and source references. |
| IndicShield | Detect supported Indian identifiers, email addresses, contextual names, and addresses using patterns and local NER/OCR. Review findings and export checked redactions or redacted extracted text. |
| IndicTranslate | Run local IndicTrans2 English–Indic translation and Indic–Indic translation through English. Review editable segments and export TXT or structured DOCX. Without weights, enter manual translation drafts. |
| ForumNotes | Transcribe WAV, MP3, or M4A with local Whisper and FFmpeg, or upload a transcript. Review timestamped text, generate extractive minutes, edit saved drafts, and export DOCX. |

## Architecture

```mermaid
flowchart TD
  Browser[React · TypeScript · Vite] --> API[FastAPI on localhost]
  API --> Change[ChangeLens]
  API --> RAG[Institutional RAG]
  API --> Shield[IndicShield]
  API --> Translate[IndicTranslate]
  API --> Meetings[ForumNotes]
  RAG --> BGE[Local hashing or BGE-small]
  Shield --> Detection[Patterns · spaCy/Presidio · local OCR]
  Translate --> MT[Local IndicTrans2]
  Meetings --> Speech[FFmpeg · local Whisper]
  API --> DB[(SQLite)]
  API --> Files[Private local document storage]
```

Python handles extraction, comparison, retrieval, redaction, and reports. SQLite stores jobs, indexes, and drafts. The application creates runtime directories under `backend/data/`. Hash routes allow direct workspace reloads. Existing styles preserve the dark interface and workflow animations.

## Requirements

- Python 3.11–3.13. Windows verification used Python 3.11.0.
- Node.js 20.19+ in the Node 20 series, or 22.12+, and npm. Windows verification used Node 24.11.0 and npm 11.6.1.
- FFmpeg on PATH for audio. The verified workstation binary was FFmpeg 9.1.
- Internet access for dependencies and explicit model preparation. Normal local providers use cached weights.
- CPU processing is supported. GPU processing requires compatible PyTorch. GPU performance and maximum workloads remain unverified.
- Bidirectional translation needs about 1.7 GB for its two checkpoints, plus runtime memory and other model caches. Use one model-heavy workflow at a time on memory-constrained systems.

The backend is intended for one operator on a trusted workstation. Keep it bound to loopback.

## Installation

```sh
git clone https://github.com/PraneshS19/Synora.git
cd Synora
```

### Windows PowerShell

```powershell
python -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\backend\.venv\Scripts\python.exe -m spacy download en_core_web_sm
if (-not (Test-Path backend/.env)) { Copy-Item backend/.env.example backend/.env }
npm.cmd ci
```

Start the backend in one terminal and the frontend in another.

```powershell
.\backend\.venv\Scripts\python.exe backend/run.py
```

```powershell
npm.cmd run dev
```

Open `http://localhost:5173/`. The API health endpoint is `http://127.0.0.1:8000/api/health`. The Python application entry point initializes the FFmpeg path on Windows and enforces loopback binding. Stop each foreground server with Ctrl+C.

Interactive API contracts are available at `http://127.0.0.1:8000/docs` while the backend runs.

### Linux

Native Fedora execution remains unverified. The corresponding commands are below. Install FFmpeg through the operating system's package manager before using audio.

```sh
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install --upgrade pip setuptools
backend/.venv/bin/python -m pip install -r backend/requirements.txt
backend/.venv/bin/python -m spacy download en_core_web_sm
test -f backend/.env || cp backend/.env.example backend/.env
npm ci
backend/.venv/bin/python backend/run.py
```

Run `npm run dev` in a second terminal.

## Local AI configuration

Install the optional manifest with the virtual environment's Python.

```powershell
.\backend\.venv\Scripts\python.exe -m pip install --no-cache-dir --build-constraint backend/constraints-build.txt -r backend/requirements-ai.txt
```

Prepare these snapshots explicitly from the repository root. On Linux, substitute `backend/.venv/bin/python` for the executable.

```powershell
.\backend\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('BAAI/bge-small-en-v1.5', revision='5c38ec7c405ec4b44b94cc5a9bb96e735b38267a')"
.\backend\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('prajdabre/rotary-indictrans2-en-indic-dist-200M', revision='23249dd48107a6207a4ac1fba62789c884458f0f')"
.\backend\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('prajdabre/rotary-indictrans2-indic-en-dist-200M', revision='00213ee82929050694b162123bb26a8dc177cdae')"
.\backend\.venv\Scripts\python.exe -c "import whisper; whisper.load_model('base', device='cpu')"
```

Set the following in `backend/.env` and restart the backend.

```dotenv
EMBEDDING_PROVIDER=sentence_transformers
TRANSLATION_PROVIDER=indictrans2
AUDIO_PROVIDER=whisper
```

Hashing embeddings remain the default. Translation defaults to editable blank drafts, and audio transcription defaults to disabled. Weights stay in the user's Hugging Face and Whisper caches. IndicTrans2 permits only pinned checkpoints and requires custom model/tokenizer code for its Rotary architecture. Whisper checks cached model bytes before loading. Missing weights produce preparation instructions.

Use pip 26.3 or a version supporting `--build-constraint` for the AI installation. The build constraint selects setuptools 84.1.0 because 84.2.1 produced a metadata-only Whisper wheel during clean Windows verification. Disabling the cache prevents reuse of that incomplete wheel. To repair an existing environment with that packaging failure, rebuild Whisper explicitly.

```powershell
.\backend\.venv\Scripts\python.exe -m pip install --no-cache-dir --force-reinstall --no-deps --build-constraint backend/constraints-build.txt openai-whisper==20250625
```

## Using the workspaces

1. **ChangeLens** — Select original and revised files, choose comparison options, and compare. Review changes before downloading. Similarity measures normalized text sequence agreement.
2. **Institutional RAG** — Add documents, name a collection, and ask a question. Check the evidence. Retrieval thresholds are heuristic and can miss evidence or retrieve unrelated passages.
3. **IndicShield** — Choose categories, inspect findings, select values or enter manual terms, then redact and verify. Unselected findings remain. Invalid checksums still require review. Complex DOCX structures block original-format export. Extracted-text downloads cover supported extraction and can omit source structures.
4. **IndicTranslate** — Choose languages and upload documents or paste text. Translate, review segments, save edits, and download. Tamil-to-Hindi uses English as a pivot. Oversized individual segments fail with a split instruction. Outputs carry no calibrated translation probability.
5. **ForumNotes** — Transcribe audio or upload/paste a transcript. Correct recognition before generating minutes. Review decisions, owners, and dates, save edits, and download DOCX. Whisper provides timestamps without speaker diarization.

## Production build

```powershell
npm.cmd ci
npm.cmd run build
$env:ENVIRONMENT = 'production'
.\backend\.venv\Scripts\python.exe backend/run.py
```

FastAPI serves `dist/` and `/api` together at `http://127.0.0.1:8000/`. Linux uses `ENVIRONMENT=production backend/.venv/bin/python backend/run.py` after `npm ci` and `npm run build`.

For a local preview, run the backend and `npm run preview` separately. Preview proxies `/api` to port 8000. If an older `.env` overrides `CORS_ORIGINS`, include `http://localhost:4173`. Vite exits if its configured port is occupied.

## Tests

Run from `backend/` using the installed environment.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q app
.\.venv\Scripts\python.exe -m pytest -v
```

Base installations can run the document/API regression set without optional AI packages.

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_api.py tests/test_changelens.py tests/test_indicshield.py tests/test_security_and_regressions.py -v
```

The full suite requires cached AI weights, FFmpeg, and Windows speech synthesis for live audio fixtures. Live tests exercise actual inference. Some API failure-path tests use controlled provider doubles. Install pytest-cov and run `python -m pytest --cov=app --cov-branch --cov-report=term-missing` to measure coverage.

Windows CPU verification in the clean full AI environment collected 80 tests, with 80 passing, zero failures or skips, and four warnings in 175.21 seconds. The warnings comprise three target-tokenizer deprecations and one Starlette TestClient deprecation. Measured coverage was 86.79% of statements and 75.21% of branches. The clean base environment passed 72 tests with one TestClient warning. TypeScript and the clean production build passed. Edge exercised all five workspaces at 1440×900, 768×1024, and 390×844. These results cover the tested fixtures and do not establish general translation, retrieval, transcription, or redaction accuracy.

## Project structure

```text
src/
  App.tsx                 Navigation, landing page, workflow previews
  api.ts                  Typed backend client
  components/             Shared file queue and download helper
  features/               Five workspace components
  main.tsx, modules.ts, routing.ts
  *.css                   Existing visual styles
backend/
  app/
    main.py, config.py, utils.py
    models/               API schemas
    providers/            Local embeddings, translation, audio, answers
    services/             Processing, storage, report generation
  tests/                  API, security, document, and live tests
  requirements.txt
  requirements-ai.txt
  constraints-build.txt    Verified Python build-backend constraint
  .env.example
  run.py
LICENSE
THIRD_PARTY_NOTICES.md
```

## Privacy and limitations

Originals, extracted text, detected values, indexes, and drafts persist locally. Protect workstation storage. Ordinary deletion is not secure erasure, and backups may retain data. The application has no user authentication or tenant separation. Host and Origin controls restrict browser access to supported localhost origins.

Size and archive limits reduce resource abuse, but extreme documents and OCR can still consume substantial CPU and memory. Automated redaction checks cover selected values and supported text, OCR, XML, and metadata. They cannot establish that a document contains no sensitive data. Visually inspect outputs before sharing, especially scans, handwriting, overlapping objects, and unsupported structures.

Offline tests intercept Python socket/DNS calls and enforce cache flags. They do not enforce OS-level isolation for native libraries, subprocesses, or browser background traffic. Explicit initial downloads require network access. The application uses local processing providers.

### AI dependency security status

Sentence Transformers 5.6.0 fixes the local model trust bypass reported as PYSEC-2026-4164. Transformers 5.24.1 was tested and proved incompatible with the pinned IndicTrans2 tokenizer and toolkit. The compatible manifest retains Transformers 4.57.6, so dependency scanners continue to report the following upstream advisories. Publication requires review of this retained dependency risk.

| Advisory | Prerequisite and application scope |
| --- | --- |
| PYSEC-2025-217 | Unsafe X-CLIP checkpoint conversion. SYNORA performs inference and does not invoke conversion utilities. |
| PYSEC-2026-2288 | Trainer RNG checkpoint deserialization with PyTorch below 2.6. SYNORA uses inference and requires PyTorch 2.6+. |
| PYSEC-2026-2289 | Attacker-controlled attention implementation in model configuration. SYNORA restricts model identifiers and revisions, loads locally, and explicitly selects eager attention. |
| PYSEC-2026-2290 | Nested custom-code loading through LightGlue. SYNORA loads BGE/BERT and pinned Rotary IndicTrans2 models. |
| PYSEC-2026-3929 | Tokenizer/processor save path traversal through chat-template keys. SYNORA does not save tokenizers or processors. |
| PYSEC-2026-4174 | Remote custom generation code cached before trust consent. SYNORA loads pinned local checkpoints and does not select remote custom generation code. |

These restrictions limit the affected application paths. They do not patch the underlying library. Keep caches and the application directory under the workstation operator's control. See the [PyPA advisory database](https://github.com/pypa/advisory-database) and [Sentence Transformers advisory](https://github.com/advisories/GHSA-jhr6-gm9c-rqjv).

## License

SYNORA is licensed under GNU AGPL-3.0 with repository-owner authorization. Include the license, notices, and corresponding source when distributing the application, and meet network-source requirements for modified deployments. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md). Models and dependencies retain their own terms. Redacted PDFs retain PyMuPDF producer attribution.
