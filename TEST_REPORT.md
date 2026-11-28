# SYNORA Test & Verification Report

Date: 2026-11-28  
Branch: `feature/complete-synora`

---

## 1. Automated Backend Tests (`pytest`)

Command:
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest tests/test_changelens.py tests/test_indicshield.py tests/test_security_and_regressions.py tests/test_api.py -v
```

Observed Result:
- **60 passed, 1 skipped** in `22.05s`
- Skipped test: `tests/test_api.py::test_meeting_audio_live_smoke_test` (FFmpeg is not installed on system `PATH` in the test environment).

Live provider smoke test command:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_live_providers.py -v
```
Observed Result:
- **2 skipped** in `0.33s` (`test_live_indictrans2_smoke_test` skipped because optional `transformers`/`torch`/`sentencepiece`/`IndicTransToolkit` packages are not installed in `backend/.venv`; `test_live_whisper_audio_smoke_test` skipped because `ffmpeg` is not on `PATH`).

### Coverage Breakdown
- **ChangeLens (`test_changelens.py`)**: 5/5 passed — identical documents (0 changes), additions/removals/modifications with numbers/dates/Tamil Unicode, paragraph movement detection, DOCX headings/tables + JSON/TXT/DOCX exports + cross-format comparison, PDF comparison + encrypted/scanned PDF error handling.
- **IndicShield (`test_indicshield.py`)**: 6/6 passed — Verhoeff & Luhn checksum validators, TXT multi-category scan + masking + redaction + verification (and zero raw-secret leak check across `maskedPreview`, `contextSnippet`, and `note`), clean document zero-PII result, DOCX multi-run + table + header + metadata scrubbing, PDF true text-stream redaction + metadata scrub, scanned image PDF OCR detection + pixel redaction.
- **Security & Regressions (`test_security_and_regressions.py`)**: 6/6 passed — health endpoint 5-module/capability reporting + security headers, DOCX ZIP-bomb & invalid archive rejection, cross-module file isolation (`403`), RAG long-paragraph chunking & clean answer prose, echoed-translation confidence guard, ForumNotes abbreviation-aware sentence splitting (`Dr. Sharma`).
- **Existing Platform Suite (`test_api.py`)**: 43 passed, 1 skipped.

---

## 2. Frontend Production Build

Command:
```powershell
npm run build
```

Observed Result:
- `tsc -b && vite build` completed in `232ms` with **0 errors**.
- Output artifacts: `dist/index.html` (`0.45 kB`), `dist/assets/index-CJyrtjt4.css` (`45.16 kB`), `dist/assets/index-Box1dgLN.js` (`296.27 kB`).

---

## 3. End-to-End Browser Verification (`http://localhost:5173/`)

Verified live against FastAPI backend (`http://127.0.0.1:8000`) and Vite frontend (`http://localhost:5173/`):
- **Landing & Suite (`#/suite`)**: Rendered cleanly; all 5 module cards present.
- **ChangeLens (`#/change/workspace`)**: Uploaded `policy_v1.txt` & `policy_v2.txt`, observed similarity `78.2%`, Added `+1`, Removed `-1`, Modified `1`, word-level highlights, working category filters, and DOCX/JSON/TXT download buttons.
- **Institutional RAG (`#/rag/workspace`)**: Uploaded `policy_v1.txt`, indexed 3 passages, queried `"When does the student admissions portal open?"`, received grounded answer mentioning `"15 July 2026"` with 3 citation cards.
- **IndicShield (`#/shield/workspace`)**: Uploaded `pii_sample.txt`, inspected 8 findings with masked previews and risk badges, applied redaction & verification (`Redacted: 7`, `Metadata cleared: Yes`), and verified download buttons. (Post-E2E fix applied and verified in `test_indicshield.py` so neighboring PII and mobile rationale notes also remain masked.)
- **IndicTranslate (`#/translate/workspace`)**: Verified `English` option in target language dropdown, created English $\rightarrow$ Tamil draft job, edited segment in review textarea, and persisted `PUT` update (`HTTP 200`).
- **ForumNotes (`#/meeting/workspace`)**: Uploaded `meeting_sample.txt`, generated structured minutes (Executive Summary, Discussion Topics, Formal Decisions, Action Items with Maya / `10 November 2026`), and saved draft edits (`HTTP 200`). (Post-E2E fix applied in `src/App.tsx` so uploading a new transcript/audio file clears any previously hydrated draft transcript.)
- **Mobile & Keyboard Accessibility (`390x844`)**: Zero horizontal overflow across `#/change/workspace` and `#/suite`; `Tab` navigation focuses upload controls, checkboxes, and module cards.
