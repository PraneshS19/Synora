# SYNORA

SYNORA is a model-agnostic, local-first institutional document intelligence platform supporting compatible local generative language models through configurable inference providers. A React interface connects to FastAPI for document comparison, grounded questions, sensitive-information review, translation, and meeting documentation.

## Features

| Workspace | Supported processing |
| --- | --- |
| ChangeLens | Compare TXT, DOCX, and searchable PDF files, including cross-format inputs. Review added, removed, modified, and moved text with source locations. Export JSON, TXT, or DOCX reports. |
| Institutional RAG | Index private collections using local hashing or configured cached Sentence Transformers embeddings. Standard mode retrieves excerpts; Enhanced mode combines dense retrieval, Unicode BM25, rank fusion, optional reranking, and source-checked local generation. Inspect quotations and collection-scoped follow-ups. |
| IndicShield | Detect supported Indian identifiers, email addresses, contextual names, and addresses using patterns and local NER/OCR. Review findings and export checked redactions or redacted extracted text. |
| IndicTranslate | Run local IndicTrans2 English–Indic translation and Indic–Indic translation through English. Review editable segments and export TXT or structured DOCX. Without weights, enter manual translation drafts. |
| ForumNotes | Transcribe WAV, MP3, or M4A with local Whisper and FFmpeg, or upload a transcript. Generate Standard extractive minutes or Enhanced local-AI findings with verified quotations, timestamps, decisions, and assignments. Edit saved drafts and export DOCX with source evidence. |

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
  RAG --> Generation[Shared local generative provider]
  Meetings --> Generation
  Generation --> Runtime[Ollama or local OpenAI-compatible server]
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
- Standard workflows run on CPU. Generative device support belongs to the external runtime; optional neural translation and audio use PyTorch. GPU capacity beyond the observed profiles remains unverified.
- Bidirectional translation needs about 1.7 GB for its two checkpoints, plus runtime memory and other model caches. Use one model-heavy workflow at a time on memory-constrained systems.

The backend is intended for one operator on a trusted workstation. Keep it bound to loopback.

## Local generative AI

Standard is the default processing mode and works without an LLM. Enhanced mode uses the same selected local model for RAG and ForumNotes. Every response records the requested and actual mode, provider, model identity, and any fallback reason. Missing runtimes, context overflow, invalid output, or failed evidence checks retain a usable Standard result with a visible explanation. Cancelled requests release SYNORA's inference queue; an external server may take additional time to stop its own work.

With `LLM_PROVIDER=auto`, model discovery contacts only recognized loopback endpoints: Ollama on port 11434, LM Studio on 1234, and an OpenAI-compatible server on 8080. SYNORA does not scan drives or networks, start executables, download weights, or unload server models. Use an already installed model by starting its local API server, opening either workspace, pressing **Refresh models**, and selecting it. The selection is stored in the local SQLite database. A missing selected model never silently changes to another one. Switching is blocked while inference is active or queued, and each request retains its model snapshot.

Chat capability comes from runtime metadata rather than model-name lists. Embedding models are excluded. Entries without explicit chat metadata, including generic `llm` entries, require an explicit selection and a small instruction-following probe before use. This may load the model through its runtime and has a bounded 60-second initialization window. Saved selections are retained, but unverified chat capabilities must be checked again in a new SYNORA runtime session. Register additional models using the runtime's own import facilities, then refresh SYNORA; there is no import or download endpoint in SYNORA.

| Configuration | Default / behavior |
| --- | --- |
| `LLM_PROVIDER` | `auto`; alternatively `ollama`, `openai_compatible`, or `extractive` to disable generation (`local` remains a legacy alias) |
| `LLM_BASE_URL` | Empty for recognized defaults; explicit provider required for another literal loopback HTTP(S) origin or `/v1` root |
| `LLM_MODEL` | `auto`; optional exact runtime model ID for initial selection; saved UI selection takes precedence |
| `LLM_CONTEXT_SIZE` | 4096; capped at the selected model's advertised context and 32768 |
| `LLM_MAX_OUTPUT_TOKENS` | 768; also bounded by context size |
| `LLM_TIMEOUT_SECONDS` | 120 including queue and one schema correction; maximum 600 |
| `LLM_MAX_PENDING_REQUESTS` | 2 waiting requests, one active generation |
| `LLM_CPU_THREADS` | Up to six by default, sent to Ollama |
| `LLM_REASONING_EFFORT` | Empty; optional OpenAI-compatible `none`, `minimal`, `low`, `medium`, or `high` when supported by the server/model |

URLs with remote hosts, credentials, query strings, or arbitrary paths are rejected. Proxies and redirects are disabled. No cloud API key is required. OpenAI compatibility refers to the local HTTP protocol; SYNORA does not call OpenAI's hosted API.

The byte-based context budget deliberately overestimates tokenizer cost to avoid silent truncation. For comparisons involving several passages or larger meeting batches, a compatible runtime can use `LLM_CONTEXT_SIZE=8192`; verify its loaded context and available memory first. The smaller default may retain fewer passages or explicitly fall back.

Initial Windows verification reused the existing `qwen3:4b` Q4_K_M artifact through Ollama 0.40.18. Runtime metadata identifies it as **Qwen3-4B-Thinking-2507**, rather than the Instruct variant. Its digest is `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`; no duplicate download was performed. Generation also passed with the already installed `qwen3.5-9b-uncensored-hauhaucs-aggressive` Q4_K_M through LM Studio's OpenAI-compatible API using `LLM_REASONING_EFFORT=none`. Without that setting, this model exhausted the output budget on reasoning and correctly fell back. These checks do not establish support for every model family or server. Direct GGUF loading inside Python is not implemented.

The tested workstation has an i5-13420H, 16 GB RAM, and an RTX 4050 Laptop GPU with 6 GB VRAM. Ollama reported approximately 2.90 GB of model VRAM with a 4096-token context for the 4B model. Embeddings and reranking use CPU to leave GPU headroom. Device placement, model loading, and CPU fallback for generation belong to the external runtime. Avoid simultaneous large models on limited memory; the 9B alternate can spill beyond GPU capacity. Native Fedora execution remains unverified.

A separate native Ollama CPU-only probe (`num_gpu=0`) returned valid structured output: nine output tokens in 7.0 seconds including initialization, 4096-token context, approximately 2.91 GB model memory, and zero model VRAM reported by the runtime. This verifies a small CPU inference case, not CPU throughput for whole document workflows.

Evidence is treated as data, with no tools available to the generator. Outputs must pass strict JSON schemas and deterministic checks for source identity, exact quotations, numerical values, supported arithmetic, lexical support, and basic negation. These checks are conservative, not a general proof of entailment: human review remains necessary, especially for conflicting policies, paraphrases, and multilingual material. Only recent user questions are retained for follow-ups; generated answers do not become evidence. Conversations are scoped to one collection and can be reset.

Meeting analysis uses at most 16 bounded transcript batches and a ten-minute overall generation budget. Verified findings are merged deterministically. Proposals cannot become confirmed decisions without approval evidence; owners and deadlines require explicit transcript support. Exceeding these limits produces an explicit Standard fallback retaining the full transcript. Exports retain source quotations and processing metadata; quotations must be reviewed again after manual edits.

### Embeddings and optional reranking

`EMBEDDING_PROVIDER=local` uses normalized hashing vectors without weights. `sentence_transformers` loads only a prepared local Hugging Face snapshot. BGE-small retains its reviewed default revision. Other compatible sentence-pooling models require `SENTENCE_TRANSFORMER_MODEL` and a 40-character reviewed `SENTENCE_TRANSFORMER_REVISION`; custom Python modules and remote code are rejected. Native query/document prompts are honored, or set an explicit `SENTENCE_TRANSFORMER_QUERY_PREFIX`. Indexes record model, revision, dimension, normalization, and prompt configuration. A mismatch returns a reindex instruction instead of mixing incompatible vectors.

For an independently configured cached sequence-classification reranker, set `RERANKER_MODEL` and its exact `RERANKER_REVISION`. Missing or incompatible rerankers retain hybrid ranking with an explicit warning. BGE-M3 and BGE reranker weights were not installed for this release verification; their real inference is not claimed as verified. Prepare and review additional artifacts explicitly outside SYNORA, including their licenses. Changing the embedding configuration requires rebuilding existing collections.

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

Hashing embeddings remain the default. Translation defaults to editable blank drafts, and audio transcription defaults to disabled. Weights stay in the user's Hugging Face and Whisper caches. IndicTrans2 permits only pinned checkpoints and requires reviewed custom model code and the retained local tokenizer for its Rotary architecture. Whisper checks cached model bytes before loading. Missing weights produce preparation instructions.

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
.\.venv\Scripts\python.exe -m pytest tests/test_api.py tests/test_changelens.py tests/test_indicshield.py tests/test_security_and_regressions.py tests/test_rag_evaluation.py tests/test_local_ai.py tests/test_hybrid_evaluation.py -v
```

The full suite requires cached AI weights, FFmpeg, and Windows speech synthesis for live audio fixtures. Live tests exercise actual inference. Some API failure-path tests use controlled provider doubles. Install pytest-cov and run `python -m pytest --cov=app --cov-branch --cov-report=term-missing` to measure coverage.

From the repository root, `npm run test:frontend` starts an isolated dev server and verifies that synthetic backend and environment canaries are denied through normal and `/@fs/` routes, including Windows casing variants. The integration test uses Node's built-in test runner and is included in CI.

Final Windows verification used isolated clean checkouts and fresh dependency environments. The full suite passed **202 tests with zero failures or skips** in 372.26 seconds under concurrent verification workloads. The base environment, without optional AI packages, passed **191 tests** in 79.84 seconds. Backend statement coverage was **86.41%** and branch coverage **73.59%**. Twelve full-suite warnings came from the pinned translation model's deprecated attention-mask API; the base environment reported one Starlette/httpx compatibility deprecation. Both environments passed `pip check`. The clean dependency scans reported no known vulnerabilities; the source-pinned toolkit and official spaCy model are unindexed and separately reviewed. No advisory exclusions are used. TypeScript, static checks, npm audit, fresh frontend installation, and production builds passed.

Headless Edge exercised all routes at **1440×900, 768×1024, and 390×844** in development and production preview: 72 route/viewport scans, with no reported WCAG A/AA violations, horizontal overflow, or JavaScript errors. Interactive checks covered comparison exports, verified text redaction, manual translation save/export, Standard and genuine Enhanced RAG, explicit model selection, cancellation/stale-response rejection, and meeting generation/edit/save/DOCX/reload. These checks are not a full accessibility certification. Native Fedora and OS-enforced offline isolation remain unverified.

The reproducible synthetic fixtures are in `backend/tests/test_hybrid_evaluation.py`; real cached BGE inference is checked in `test_live_providers.py`. The broad policy fixture contains eight sources and 32 questions, including multilingual questions, multi-source questions, and three unsupported topics. Hashing and BGE-small dense/hybrid retrieval all achieved recall@4 of 1.00 on its 29 supported questions; this easy fixture does not distinguish the retrievers.

The separate hard-reference fixture contains 20 near-identical circulars and 20 exact-reference questions. With the pinned BGE-small snapshot:

| Retrieval | Recall@4 | Mean reciprocal rank |
| --- | ---: | ---: |
| Dense | 0.45 | 0.2080 |
| Hybrid BM25 + dense + RRF | 0.85 | 0.6938 |

In the final 32-question live run using the installed LM Studio 9B model, reasoning disabled and an 8192-token profile, 26 requests completed in genuine Enhanced mode and six used explicit Standard processing. Three of those were pre-generation refusals for unsupported topics; two failed arithmetic-source validation and one failed lexical evidence support. Unsupported-topic refusals improved from 1/3 in Standard to 3/3 in Enhanced. Median end-to-end response times were 0.032 seconds for Standard and 7.781 seconds for Enhanced in this fixture. These small synthetic results do not establish general answer accuracy.

Six meeting fixtures covered confirmed decisions, proposals, missing owners, disagreement, instruction-like source text, and a longer transcript. The confirmed case produced a genuine Enhanced summary, the 15000-rupee decision, Maya's Friday action, and correct timestamps. The five harder cases explicitly retained Standard output when validation failed. Negated or tentative approvals remain pending review in Standard fallback; genuine agreements to prohibit an action remain agreed. Multi-source arithmetic and complex meeting paraphrases can still fall back, and require source review. Do not treat either model as a general calculator or an approval authority.

The reused 4B model also completed real Enhanced RAG and meeting requests on the final processing path, with the same artifact digest and no weight download. Recorded response times under concurrent verification were 38.52 and 33.89 seconds respectively; smaller earlier isolated checks took approximately 10.70 and 12.48 seconds. These are observed workloads, not capacity guarantees. BGE-M3 and a real reranker artifact were not installed or claimed as verified.

## Project structure

```text
src/
  App.tsx                 Navigation, landing page, workflow previews
  api.ts                  Typed backend client
  components/             File queue, downloads, local AI controls/status
  features/               Five workspace components
  main.tsx, modules.ts, routing.ts
  *.css                   Existing visual styles
tests/                    Frontend private-file HTTP regression
backend/
  app/
    main.py, config.py, utils.py
    models/               API schemas
    providers/            Local HTTP generation, embeddings, reranking, translation, audio
    runtime/              Model selection, queue, cancellation, immutable snapshots
    services/             Hybrid retrieval, grounding, meeting batches, storage, reports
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

Vite explicitly denies direct static access to the private backend, model, and tooling directories while retaining its built-in environment/certificate exclusions. Development file watching also excludes these directories. Document access continues through the backend's validated API routes.

Size and archive limits reduce resource abuse, but extreme documents and OCR can still consume substantial CPU and memory. Automated redaction checks cover selected values and supported text, OCR, XML, and metadata. They cannot establish that a document contains no sensitive data. Visually inspect outputs before sharing, especially scans, handwriting, overlapping objects, and unsupported structures.

Offline tests intercept Python socket/DNS calls and enforce cache flags. They do not enforce OS-level isolation for native libraries, subprocesses, or browser background traffic. Explicit initial downloads require network access. The application uses local processing providers.

### AI dependency security status

The optional manifest pins Transformers 5.24.1 and Sentence Transformers 5.6.0. A local tokenizer and narrow model subclass adapt the pinned Rotary checkpoints to v5: tokenizer initialization, explicit target decoding, weight-tying metadata, and deterministic reconstruction of non-persistent rotary buffers. Generation retains eager attention without KV caching. The two translation identifiers and their source revisions remain restricted; their reviewed custom model code loads locally. The toolkit is pinned to the reviewed, unmerged [v5 compatibility fix](https://github.com/VarunGumma/IndicTransToolkit/pull/31).

The former nine scanner rows deduplicate to six Transformers advisories: X-CLIP conversion deserialization, Trainer RNG loading, attention-configuration code execution, LightGlue nested custom code, chat-template save path traversal, and generation-code download before consent. The selected release is outside their reported affected ranges. For the generation-code advisory, which does not name a patched release, the installed v5 implementation checks trust before caching the module. No advisory exclusions are used. The toolkit commit and official spaCy model wheel are not indexed by PyPI's advisory service and were reviewed separately. Keep caches under the workstation operator's control. See [upstream advisories](https://github.com/huggingface/transformers/security/advisories) and [third-party provenance](THIRD_PARTY_NOTICES.md).

## License

SYNORA is licensed under GNU AGPL-3.0 with repository-owner authorization. Include the license, notices, and corresponding source when distributing the application, and meet network-source requirements for modified deployments. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md). Models and dependencies retain their own terms. Redacted PDFs retain PyMuPDF producer attribution.
