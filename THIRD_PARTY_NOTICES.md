# SYNORA Third-Party Software & Model Notices

## 1. Repository License Status Notice

The repository owner authorized GNU AGPL-3.0 licensing for SYNORA. The complete license is in [LICENSE](LICENSE). Existing third-party components retain their respective licenses and attribution.

**Important Distribution Constraint (`PyMuPDF` / `AGPL-3.0`):**
SYNORA uses the AGPL-3.0 distribution path for [PyMuPDF](https://github.com/pymupdf/PyMuPDF). Distributions must include the applicable licenses, notices, and corresponding source. Modified network deployments must provide the source access required by AGPL section 13. PyMuPDF and MuPDF are maintained by Artifex Software. [Artifex licensing](https://pymupdf.io/licensing)

---

## 2. Python Runtime Packages (`backend/requirements.txt` & `backend/requirements-ai.txt`)

Verified against installed package metadata in `backend/.venv`:

| Package | Verified Version | Declared License | Role in SYNORA |
| :--- | :--- | :--- | :--- |
| `fastapi` | `0.165.0` | MIT | Local REST API server framework |
| `uvicorn` | `0.55.0` | BSD-3-Clause | ASGI server runner |
| `pydantic` | `2.14.4` | MIT | Schema validation |
| `pypdf` | `7.2.0` | BSD-3-Clause | PDF text parsing & encryption detection |
| `cryptography` | `50.0.2` | Apache-2.0 OR BSD-3-Clause | AES-encrypted PDF handling via `pypdf` |
| `python-docx` | `1.2.0` | MIT | DOCX extraction, redaction, and report building |
| `pymupdf` | `2.2` | **GNU AGPL-3.0** / Artifex Commercial | True PDF text/pixel redaction, metadata scrub, rasterization |
| `pillow` | `13.0.0` | MIT-CMU | Image handling & synthetic verification fixtures |
| `pytesseract` | `0.3.13` | Apache-2.0 | Optional Python wrapper for Tesseract CLI |
| `rapidocr-onnxruntime` | `1.4.4` | Apache-2.0 | Pure-pip local ONNX OCR fallback for scanned PDFs |
| `defusedxml` | `0.7.1` | PSFL | Safe XML parsing dependency |
| `presidio-analyzer` | `2.2.366` | MIT | Local PII NER orchestrator |
| `spacy` | `3.8.18` | MIT | Local NLP runtime |
| `en_core_web_sm` | `3.8.0` | MIT | English spaCy statistical NER model |
| `scikit-learn` | `1.9.1` | BSD-3-Clause | Local 256-dim `HashingVectorizer` in RAG |
| `numpy` | `2.4.6` | BSD-3-Clause / multi-permissive | Vector math |
| `httpx` | `0.29.0` | BSD-3-Clause | HTTP transport for API regression tests |
| `torch` *(optional AI)* | `2.15.0` | BSD-3-Clause / Apache-2.0 / multi-permissive | Tensor runtime for IndicTrans2, BGE, Whisper |
| `transformers` *(optional AI)* | `4.57.6` | Apache-2.0 | Seq2Seq model loading for IndicTrans2 |
| `huggingface-hub` *(optional AI)* | `0.36.2` | Apache-2.0 | Explicit local cache snapshots |
| `sentence-transformers` *(optional AI)* | `5.6.0` | Apache-2.0 | Optional semantic embedding loader |
| `openai-whisper` *(optional AI)* | `20250625` | MIT | Local offline speech-to-text |
| `indictranstoolkit` *(optional AI)* | `1.1.1` | MIT | Script pre/post-processing for IndicTrans2 |

---

## 3. Model Checkpoints Verified & Cached Offline

| Model / Checkpoint | License | Provider / Source | Usage in SYNORA |
| :--- | :--- | :--- | :--- |
| `prajdabre/rotary-indictrans2-en-indic-dist-200M` | **MIT** | Hugging Face (`prajdabre`, RoPE IndicTrans2 reproduction) | Default ungated local En $\rightarrow$ Indic translation checkpoint |
| `prajdabre/rotary-indictrans2-indic-en-dist-200M` | **MIT** | Hugging Face (`prajdabre`, RoPE IndicTrans2 reproduction) | Default ungated local Indic $\rightarrow$ En translation checkpoint |
| `BAAI/bge-small-en-v1.5` | **MIT** | Hugging Face (`FlagOpen` / `BAAI`) | Optional 384-dim semantic embedding model (`EMBEDDING_PROVIDER=sentence_transformers`) |
| `openai/whisper` (`base`) | **MIT** | OpenAI Whisper cache (`~/.cache/whisper`) | Optional local audio transcription (`AUDIO_PROVIDER=whisper`) |
| `en_core_web_sm` (`3.8.0`) | **MIT** | Explosion AI / spaCy | Offline English NER in IndicShield |

---

## 4. External System Binary Notice

* **FFmpeg** runs as an external process for upload checks and ForumNotes decoding. Its license depends on the installed binary build. SYNORA uses the workstation installation.
