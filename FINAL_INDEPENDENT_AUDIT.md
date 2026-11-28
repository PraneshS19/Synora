# SYNORA v1.0.0 independent release audit

## Release verdict

**FAIL for publication.** The five local modules performed real processing in the verified Windows scenarios. The AI dependency scan reports unresolved advisories, including a critical Sentence Transformers model-loading advisory. The project has no repository-wide license, and the owner has yet to confirm a distribution path for PyMuPDF. Resource bounds, full-platform coverage, and some complex redaction cases also remain open. The candidate was evaluated as a local, single-operator application.

## Repository and changes

Audit started on a clean `feature/complete-synora` at `4e6e04034fe3ab97b13e908345a8288822ce3e84`. The fetched `origin/main` is `6f97c962a0f6943274dd47cc06e3e1d718fec57e`. The four original feature commits account for 46 changed files, 6,632 insertions, and 471 deletions. GitHub advertised `main` and `synora-backend-handoff` with no matching feature ref or release tag. No upstream integration was needed.

The audit changes are local and uncommitted under the release-gate instruction. There is no audit commit, remote feature hash, PR, CI status, merge, or tag. File review covered tracked application and test paths, dependency declarations, scripts, and release documentation, with the findings below concentrated on runtime and publication risks. Tracked paths and the feature commit file list contained no model weights, generated bundles, saved uploads, private databases, virtual environments, or agent configuration. This was a tracked-path and diff review, with no claim of a complete content scan of all Git objects.

## Module verification

| Module | Verified evidence | Limits |
| --- | --- | --- |
| ChangeLens | Real TXT, PDF, and DOCX comparisons, repeated and moved passages, dates and numeric changes, source locations, JSON/TXT/DOCX outputs, and corruption handling. Edge downloaded a JSON comparison containing both changed numeric values. | Similarity is a character-sequence ratio on normalized extraction. It measures text/order similarity. It can take substantial time on unusually long repetitive inputs. Visual layout and scanned-text completeness remain outside its comparison scope. |
| Institutional RAG | Hashing-provider retrieval and collection isolation in API tests and an Edge numerical Q&A. Live 384-dimensional BGE-small inference answered the paraphrased tuition question and cited the relevant source. | Lexical and semantic retrieval use heuristics. The verified examples do not establish accuracy on conflicting sources or arbitrary multi-document questions. No broad independent benchmark was completed. Ollama remained disabled. |
| IndicShield | Real TXT, multi-run DOCX, selectable PDF, rotated PDF, and scanned/hybrid PDF fixtures, local OCR, metadata removal, selected values, deselection warnings, and independent XML/stream or downloaded byte inspection. Tracked-change exports return HTTP 409 and the supported extracted-text fallback has a distinct filename. | Residual checks cover selected values and supported structures. Unknown PDF objects, OCR misses, handwritten content, and every variant of forms, annotations, and embedded payloads were not independently verified. A clean result is limited to what the system inspected. |
| IndicTranslate | Local English↔Tamil, English↔Hindi, and Tamil→Hindi via English on pinned Rotary IndicTrans2 snapshots. DOCX structure and edit/export cases passed API tests. Edge produced real Tamil-script output from an English fixture. | GPU inference and document-wide translation quality were not measured. An oversized individual source segment fails with a split instruction instead of truncating. |
| ForumNotes | FFmpeg 9.1 decoded WAV, MP3, and M4A speech for local Whisper base inference, with timestamp, invalid/silent audio, ownership, draft edits, persistence, and DOCX regression coverage. Edge generated and reopened a transcript-based draft. | Browser audio-to-draft, every noise condition, and maximum-duration recordings were not independently exercised. Whisper does not identify speakers. |

## Findings and corrections

| Severity | Location and finding | Correction and verification |
| --- | --- | --- |
| Critical | Sentence Transformers 4.1.0 is affected by PYSEC-2026-4164, a trust-check bypass when loading a local model directory controlled by an attacker. | Unresolved dependency release blocker. The scan names 5.6.0 as a fixed version. Application exploitability and compatibility with the translation stack require further verification. |
| High | Transformers 4.57.6 has multiple published advisories. | Unresolved dependency release blocker. Several affected conversion/save paths are outside ordinary SYNORA inference, but the audit has not established non-applicability for every advisory. |
| High | `shield_service.py`, scan previews and downloads exposed source filenames and surrounding text that could include excluded or undetected identifiers. | Generic export/upload names, masked-only compatibility field, generic scan/export errors, and removal of custom labels from finding notes. Regression checks the returned audit JSON. |
| High | `shield_redactor.py`, `shield_service.py`, the DOCX export could pass with tracked, hidden, or embedded data outside normal text extraction. Overlapping extracted-text spans could leave fragments. Redoing a job also reused export paths. | Inspect package XML and relationships, block risky original-format exports, independently check the fallback, merge overlapping spans, and use separate artifact names with serialized export operations in the supported server. Tracked-change, rotated-stream, repeat-export, and Unicode regressions exercise the corrections. |
| High | `translation.py`, `requirements-ai.txt`, Transformers could execute custom model code from mutable or fallback repositories, and toolkit installation followed an unpinned Git branch. | Limit custom execution to two pinned, local snapshots, pin the toolkit commit and tested Transformers release, and require modern PyTorch for the checkpoints. Unpinned loading fails and the installed snapshots pass real inference. |
| High | `main.py`, `run.py`, CORS alone did not reject unexpected origins before dispatch and the launcher allowed arbitrary bind addresses. | Enforce loopback launch, loopback Host rules, and explicit API Origin checks. API regression and browser same-origin writes exercise both paths. |
| Medium | `rag_service.py`, `llm.py`, local responses cited retrieved passages that supplied no answer text and accepted different embedding models when dimensions matched. | Cite returned excerpts at their source, use only the chosen semantic passage for paraphrase fallback, and distinguish index model/provider identity. Live semantic regression explicitly checks the sole relevant citation. |
| Medium | `audio.py`, `storage.py`, Whisper could download weights implicitly, inferred duration after processing, and let FFmpeg use its default input protocols. | Verify the cached Whisper checkpoint hash and load by local path, limit decoded samples before inference, restrict FFmpeg input protocols, and explicitly select CPU FP32. Live format tests and missing-cache regression exercise the changes. |
| Medium | `storage.py`, `change_service.py`, multipart parsing can spool a large aggregate request before per-file validation, and long repetitive comparisons can stress CPU. | File reads are now size-bounded before materializing upload contents. Aggregate request budgets and computational stress verification remain open. |
| Medium | `shield_service.py`, `meeting_service.py`, `storage.py`, originals, raw findings, SQLite records, and drafts persist locally. | Original upload retention is intentional and ordinary deletion is not secure erasure. Existing deletion and concurrent/partial failure paths need further verification. |
| Medium | `llm.py`, `config.py`, the pre-existing optional HTTP providers can send document-derived context to an operator-selected endpoint. | Default local operation was verified. Optional OpenAI-compatible and Ollama paths remain outside the offline assurance. |
| Medium | `setup.ps1`, `setup.sh`, `start.ps1`, `start.sh`, `run.py`, `vite.config.ts`, earlier setup used npm install and allowed past failures to look like success. Production hosting instructions were incomplete. | Setup uses npm ci, verifies prerequisites and native return codes, and upgrades outdated pip/setuptools. Launch uses direct processes. Vite enforces fixed ports and proxies preview. FastAPI can serve the built dist and API together. |
| Low | `src/App.tsx`, navigation called hooks conditionally, RAG re-index used stale state, the file picker lacked Space handling, and an empty draft list triggered an unnecessary missing-resource request. | Correct hook order and request state, preserve keyboard controls and file input reset, and restore drafts from the list. Edge verified the normal routes and representative workflows without a UI redesign. |
| Low | Release documentation and test coverage had overstated checks. A raw stream assertion was caught by `except Exception`, and a tracked-change test only checked a blocked export if the implementation had already reported failure. | Make both assertions unconditional where applicable, label the older report as historical, and document actual package versions and remaining platform limits. |

## Frontend build and browser checks

Windows x64 with Node `24.11.0`, npm `11.6.1`, React and React DOM `19.3.1`, React types `19.3.0`, React Vite plugin `6.1.2`, TypeScript `7.0.2`, and Vite `8.3.4`. A separate `tsc -p tsconfig.app.json --noEmit`, `npm ci`, `npm ls --depth=0`, `npm run build`, and `npm audit` succeeded. The npm advisory scan found 0 vulnerabilities. The registry confirmed Vite's Node engine range `^20.19.0 || >=22.12.0`.

```text
vite v8.3.4 building client environment for production...
✓ 26 modules transformed.
dist/index.html                   0.49 kB │ gzip:  0.31 kB
dist/assets/index-CJyrtjt4.css   45.16 kB │ gzip:  9.98 kB
dist/assets/index-EhP04EBy.js   296.95 kB │ gzip: 88.17 kB
✓ built in 258ms
```

Playwright drove local Microsoft Edge at 1440×900, 768×1024, and 390×844. It checked keyboard entry to the suite, every workflow preview and workspace, hash navigation, reloads, horizontal overflow, local API requests and writes, representative actions for all five modules, and the ChangeLens/IndicShield download contents. Exhaustive accessibility, arbitrary request reordering, and all upload/edit/download paths at each viewport remain unverified.

The production FastAPI, Vite development, and Vite preview runs returned exit 0 with no page console errors or external page requests. The development rerun confirmed the navigation hook fix. Preview served the built assets and successfully proxied API reads and writes.

## Python and live providers

Windows CPython 3.11.0. FFmpeg `9.1-full_build-www.gyan.dev`. Torch reported CUDA unavailable in the test environment, so inference used CPU. The audited runtime distributions included FastAPI `0.165.0`, Pydantic `2.14.4`, Uvicorn `0.54.0`, PyMuPDF `2.2`, PyPDF `7.2.0`, python-docx `1.2.0`, Presidio Analyzer `2.2.366`, spaCy `3.8.18`, `en_core_web_sm` `3.8.0`, RapidOCR ONNX Runtime `1.4.4`, torch `2.15.0`, Transformers `4.57.6`, Hugging Face Hub `0.36.2`, Accelerate `1.16.0`, SentencePiece `0.2.3`, Sentence Transformers `4.1.0`, Whisper `20250625`, and IndicTransToolkit `1.1.1` from `3efb8418d0721b4ce267c2b3586899d313191357`.

The underlying commit reproduced **69 passed, 0 failed, 0 skipped, 4 warnings**, exit 0 in 90.49 s. The independent clean base environment installed the committed base manifest and the English model. `pip check` and compileall returned success. The final base regression set returned **66 passed, 0 failed, 0 skipped, 1 warning**, exit 0 in 26.11 s. The warning comes from current Starlette's preference for httpx2 in its TestClient. No production HTTP client dependency was changed to suppress it.

The final complete local-model suite collected and passed **74 of 74** tests in **114.26 s**, with 0 failures, skips, expected failures, or unexpected passes and 3 warnings. Exit code 0. The final compileall check passed.

The pinned Rotary snapshots are `23249dd48107a6207a4ac1fba62789c884458f0f` (English→Indic) and `00213ee82929050694b162123bb26a8dc177cdae` (Indic→English). Setup pins BGE to `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`. Whisper uses the official base hash from the installed library. The CPU FP16 warning was eliminated by selecting FP32 before inference. The Transformer tokenizer still emits a deprecation warning because its pinned custom codec uses the target vocabulary during decoding.

## Offline, security and licensing

The all-module offline regression blocks four Python socket and DNS entry points and sets Hugging Face offline flags. Edge recorded page requests during the verified workflows. These checks did not enforce OS-level outbound restrictions for native code, browser background processes, or subprocesses. No system firewall setting was changed. No Gemini SDK, Codex runtime package, or required cloud API was identified in the tracked manifests. The pre-existing optional OpenAI-compatible HTTP integration is distinct from local Whisper and was disabled during testing.

The initial PyPI advisory scan reported 23 rows, including duplicate records, affecting Python 3.11.0's bundled pip `22.3` and setuptools `65.5.0`. Setup now upgrades both before installing runtime packages. A repeat scan with pip `26.3` and setuptools `84.2.1` found no known vulnerabilities in the scanned base distributions. The spaCy English model is distributed separately and the PyPI feed could not audit it.

The separate installed AI-environment scan reported **10 advisory rows across two packages**, including duplicated aliases. The affected versions are Sentence Transformers 4.1.0 and Transformers 4.57.6. The rows include PYSEC-2026-4164, PYSEC-2025-217, PYSEC-2026-2288, PYSEC-2026-2289, PYSEC-2026-2290, PYSEC-2026-3929, and PYSEC-2026-4174. The model-cache trust bypass is critical according to the advisory. SYNORA does not call tokenizer save_pretrained or X-CLIP conversion in its normal flow, but this does not resolve all findings. No advisory suppression or untested major-version upgrade was applied. [Sentence Transformers advisory](https://osv.dev/vulnerability/PYSEC-2026-4164) · [Transformers custom generation advisory](https://github.com/advisories/GHSA-x9r9-c232-4q39) · [Transformers tokenizer save advisory](https://github.com/advisories/GHSA-xrqw-3rrv-vx5w)

PyPI published an official PyMuPDF 2.2 Windows wheel, and that version installed cleanly from the project's lower-bound requirement. Artifex publishes AGPL-3.0 and commercial licensing paths. The missing project license requires an owner decision, including applicable notices and source distribution terms. The notices file records dependencies without assigning a project license. [PyPI release metadata](https://pypi.org/project/PyMuPDF/2.2/) · [Artifex licensing](https://pymupdf.io/licensing)

Presidio and spaCy have MIT license files, RapidOCR publishes Apache-2.0 terms, the installed toolkit declares MIT, and Whisper ships an MIT license. The Rotary checkpoint model cards and BGE model card declare MIT. This review did not approve redistribution of model caches or bundled executables. [Presidio license](https://github.com/microsoft/presidio/blob/main/LICENSE) · [spaCy license](https://github.com/explosion/spaCy/blob/master/LICENSE) · [RapidOCR license](https://github.com/RapidAI/RapidOCR/blob/main/LICENSE) · [Toolkit](https://github.com/VarunGumma/IndicTransToolkit) · [Whisper license](https://github.com/openai/whisper/blob/main/LICENSE) · [English→Indic model card](https://huggingface.co/prajdabre/rotary-indictrans2-en-indic-dist-200M) · [Indic→English model card](https://huggingface.co/prajdabre/rotary-indictrans2-indic-en-dist-200M) · [BGE model card](https://huggingface.co/BAAI/bge-small-en-v1.5)

## Platform, performance and setup

Git Bash validated both Linux scripts with `bash -n`. PowerShell parsed both Windows scripts. The workstation processor was an Intel Core i5-13420H. Native Fedora, GPU/VRAM figures, memory or CPU peaks, long-recording capacity, and formal performance benchmarks were not verified. Build and test timings above are observed wall-clock results.

The base setup script completed successfully in an isolated directory containing spaces, including fresh virtual-environment creation, base dependencies, spaCy model installation, environment-file creation, and npm ci. Native launch, readiness checks, and cleanup of its frontend after its backend exited passed. The final pip/setuptools bootstrap upgrade was verified separately in the clean base environment.

The occupied-port test initially timed out. The Windows launcher now checks both configured ports before spawning services. Its rerun passed readiness, sibling cleanup, failure propagation, occupied-port rejection, and backend cleanup. The full combined AI clean install stalled while fetching llvmlite and was stopped. Therefore clean AI installation remains unverified, while live inference results above came from the existing complete AI environment.

## Outstanding release work

The recursive file inventory and focused code inspections do not constitute a completed line-by-line review of every tracked source file. Broader RAG evaluation, exhaustive document-structure redaction checks, full clean AI installation, native Fedora execution, and OS-enforced offline verification remain incomplete. Published AI advisories need a compatible remediation and fresh inference regression. Licensing requires the repository owner's decision.

The final local HEAD remains `4e6e04034fe3ab97b13e908345a8288822ce3e84`. There are 30 modified tracked paths and two untracked deliverables, this report and `backend/download_models.py`. Audit environments and generated evidence are ignored under `.synora-audit/`. `git diff --check` passes. The final code is uncommitted, the feature branch is unpublished, and there is no PR or configured-PR CI status to report. Publication was withheld under the user's mandatory release gates.

Run from the repository root on Windows.

```powershell
.\setup.ps1
.\start.ps1
```

To enable the optional models, run `.\setup.ps1 -WithAI -DownloadModels` in a checkout with FFmpeg on PATH. Set `TRANSLATION_PROVIDER=indictrans2` and `AUDIO_PROVIDER=whisper` in `backend/.env`. Optionally set `EMBEDDING_PROVIDER=sentence_transformers`. Existing local environments using other IndicTrans2 model names need to switch to the pinned defaults in `backend/.env.example`.

For a Windows production run.

```powershell
npm.cmd ci
npm.cmd run build
$env:ENVIRONMENT = 'production'
.\backend\.venv\Scripts\python.exe .\backend\run.py
```

Open `http://127.0.0.1:8000/`. Linux instructions remain pending native verification. The corresponding commands are `bash setup.sh --with-ai --download-models`, `bash start.sh`, and `ENVIRONMENT=production backend/.venv/bin/python backend/run.py` after `npm ci` and `npm run build`.

## Modified paths

- Backend configuration and startup: `backend/.env.example`, `backend/app/config.py`, `backend/app/main.py`, `backend/run.py`, `backend/download_models.py`, `backend/requirements-ai.txt`.
- Providers: `backend/app/providers/audio.py`, `backend/app/providers/llm.py`, `backend/app/providers/translation.py`.
- Services: `backend/app/services/rag_service.py`, `backend/app/services/shield_redactor.py`, `backend/app/services/shield_service.py`, `backend/app/services/storage.py`.
- Tests: `backend/tests/test_api.py`, `backend/tests/test_changelens.py`, `backend/tests/test_indicshield.py`, `backend/tests/test_release_verification.py`, `backend/tests/test_security_and_regressions.py`.
- Frontend, setup, and launch: `src/App.tsx`, `index.html`, `vite.config.ts`, `setup.ps1`, `setup.sh`, `start.ps1`, `start.sh`.
- Documentation and hygiene: `.gitignore`, `README.md`, `RELEASE_NOTES_v1.0.0.md`, `TEST_REPORT.md`, `SECURITY_LIMITATIONS.md`, `THIRD_PARTY_NOTICES.md`, `FINAL_INDEPENDENT_AUDIT.md`.
