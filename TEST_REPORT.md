# SYNORA Test & Verification Report

Historical implementation evidence. See [FINAL_INDEPENDENT_AUDIT.md](FINAL_INDEPENDENT_AUDIT.md) for the independent results.

Date: 2026-11-28

Branch: `feature/complete-synora`

Host Environment: Windows 11 (`win32`, Python `3.11.0`, Node/Vite `v8.3.4`)

---

## 1. Full Automated Backend Suite (`pytest`)

Command (run from `backend/` with optional AI stack installed in `backend/.venv`; Windows Registry/WinGet FFmpeg is automatically resolved onto process `PATH` by `refresh_windows_ffmpeg_path()`):
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

Exact Observed Terminal Output:
- **69 passed, 0 skipped, 4 warnings in 191.06s (0:03:11)**

### Coverage Breakdown
- `tests/test_api.py`: **44/44 passed** (including `test_meeting_audio_live_smoke_test` with real FFmpeg + Whisper).
- `tests/test_changelens.py`: **5/5 passed** (identical docs, added/removed/modified with numbers/dates/Tamil Unicode, move detection, DOCX tables/headings, cross-format `PDF` vs `DOCX`, password-protected/scanned/corrupted error handling, JSON/TXT/DOCX report consistency).
- `tests/test_indicshield.py`: **6/6 passed** (Verhoeff & Luhn validators, multi-category TXT detection/masking/redaction/verification with zero unmasked display leaks, zero-PII truthful result, DOCX multi-run/table/header/metadata scrub, PDF text-stream redaction + metadata scrub, scanned PDF OCR detection + pixel redaction).
- `tests/test_live_providers.py`: **2/2 passed** (live IndicTrans2 English $\rightarrow$ Tamil & English $\rightarrow$ Hindi; live Whisper + FFmpeg initialization).
- `tests/test_release_verification.py`: **6/6 passed**:
  - Live IndicTrans2 5-direction translation (`En->Ta`, `Ta->En`, `En->Hi`, `Hi->En`, `Ta->Hi` pivot) + structured DOCX edit/export.
  - Live ForumNotes Whisper + FFmpeg transcription across `.wav`, `.mp3`, `.m4a` spoken recordings + silent/noisy audio handling + DOCX export.
  - Large 300-paragraph + repeated-paragraph ChangeLens + `PDF` vs `DOCX` + JSON/TXT/DOCX export verification.
  - Deep IndicShield security: rotated 90° PDF, hybrid PDF (text + embedded raster image OCR), raw PDF `xref_stream` inspection, DOCX tracked-changes `409` rejection + `sanitized_txt` fallback, Hindi/Tamil deterministic rules.
  - Offline `BAAI/bge-small-en-v1.5` (`384`-dim) RAG end-to-end.
  - Strict in-process offline execution check across all 5 modules blocking non-loopback targets via `socket.create_connection`, `socket.socket.connect`, `socket.getaddrinfo`, and `socket.gethostbyname` alongside `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`. *(Note: OS-level network namespace / firewall isolation was not executed on this Windows workstation.)*
- `tests/test_security_and_regressions.py`: **6/6 passed** (5-module health & capabilities, security headers, DOCX ZIP-bomb rejection, cross-module `403` isolation, RAG long-paragraph chunking, echoed-translation guard, abbreviation-aware meeting splitting).

---

## 2. Institutional RAG Benchmark (`LocalHashing-256` vs `BAAI/bge-small-en-v1.5`)

Evaluated on a 6-document, 6-query institutional test set (direct factual, semantic paraphrase, multi-document, numerical/date, conflicting circular versions, and no-evidence refusal):

| Provider | Dim | Index Time | Avg Query Time | Precision@1 | Recall@2 | No-Evidence Refusal |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `LocalEmbeddingProvider` (Hashing) | 256 | 0.033s | 0.0012s | 4/5 (80%) | 5/5 (100%) | 1/1 |
| `SentenceTransformersEmbeddingProvider` (`BAAI/bge-small-en-v1.5`) | 384 | 0.133s | 0.0201s | **5/5 (100%)** | **5/5 (100%)** | **1/1** |

- `LocalEmbeddingProvider` missed Top-1 on semantic paraphrase (`"annual academic charges for bachelor degree"` vs `"Tuition fees for undergraduate programs"`), whereas `BGE-Small-384` ranked the correct source Top-1 (`sim=0.728`) and separated the no-evidence query (`sim=0.580`).
- `OllamaLLMProvider` (`LLM_PROVIDER=ollama`) is disabled by default and **not verified against a live Ollama server** in `v1.0.0` (`/api/health` reports `ollamaVerifiedLive: false`).

---

## 3. Multilingual NER Evaluation (`IndicShield`)

Tested `en_core_web_sm` and `xx_ent_wiki_sm` on English, Hindi, and Tamil sentences:
- **English**: `en_core_web_sm` + Presidio reliably extracts `PERSON` entities.
- **Hindi & Tamil**: Neither `en_core_web_sm` nor `xx_ent_wiki_sm` reliably recognizes Hindi or Tamil personal names/addresses (`xx_ent_wiki_sm` returned `[]` on Tamil and mislabeled Hindi names as `LOC`).
- **Outcome**: Contextual NER is scoped explicitly to English (`en_core_web_sm`); Hindi and Tamil documents rely on deterministic regex/checksum validators (`AADHAAR`, `PAN`, `IFSC`, `INDIAN_MOBILE`, `EMAIL`, `BANK_ACCOUNT`) and explicit Unicode context-label rules (`नाम:`, `पता:`, `பெயர்:`, `முகவரி:`).

---

## 4. Production Build, Startup Script & Browser QA

- **Frontend Production Build (`npm run build`)**: `tsc -b && vite build` transformed `26 modules` and built `dist/` (`dist/index.html 0.45 kB`, `dist/assets/index-CJyrtjt4.css 45.16 kB`, `dist/assets/index-Dcfm0oOt.js 296.66 kB`) in **200ms** with **0 errors**.
- **Windows Launch Script (`.\start.ps1`)**: Verified launching FastAPI backend (`http://127.0.0.1:8000/api/health` -> HTTP `200`, `ffmpeg: true`, `whisper: true`, `ollamaVerifiedLive: false`) and Vite dev server (`http://localhost:5173` -> HTTP `200`), followed by clean shutdown.
- **Production Browser QA (`vite preview` on `http://localhost:5173` + live AI backend)**:
  - **0 browser console errors** across Landing, `#/suite`, and all 5 module workspaces.
  - Verified live **IndicShield** (valid vs invalid-checksum Aadhaar distinction, masked previews/contexts/notes, deselected-finding warning, explicit non-guarantee notice), live **IndicTranslate** (English $\rightarrow$ Tamil neural translation & edit save), live **ForumNotes** (`meeting_spoken.wav` Whisper transcription, auto-clear of stale transcript on new upload, grounded minutes & draft save), live **Institutional RAG** (`sentence_transformers` 384-dim retrieval & citations), and **ChangeLens**.
  - Verified **0 horizontal overflow** across Desktop (`1440x900`), Tablet (`768x1024`), and Mobile (`390x844`), and working `Tab` keyboard navigation.

---

## 5. Clean-Checkout Installation & Platform Coverage

- Cloned branch `feature/complete-synora` into `%TEMP%\synora_v1_clean2` and executed `.\setup.ps1`:
  - Created fresh `backend\.venv`, installed `backend/requirements.txt`, downloaded `en_core_web_sm==3.8.0`, created `backend\.env`, ran `npm install` (`68 packages`, `0 vulnerabilities`).
  - `npm run build` built in `311ms` (`0` errors).
  - Base `pytest` (`tests/test_api.py`, `tests/test_changelens.py`, `tests/test_indicshield.py`, `tests/test_security_and_regressions.py`): **61 passed, 0 skipped, 1 warning in 41.45s** (`test_meeting_audio_live_smoke_test` passed without manual PATH edits via automatic Windows Registry / WinGet FFmpeg resolution).
- **Linux / Fedora Status**: `setup.sh` and `start.sh` passed Git Bash `bash -n` syntax validation; live **Fedora Linux runtime verification is pending**.
