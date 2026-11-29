# SYNORA Third-Party Software & Model Notices

## 1. Repository License Status Notice

The repository owner authorized GNU AGPL-3.0 licensing for SYNORA. The complete license is in [LICENSE](LICENSE). Existing third-party components retain their respective licenses and attribution.

**Important Distribution Constraint (`PyMuPDF` / `AGPL-3.0`):**
SYNORA uses the AGPL-3.0 distribution path for [PyMuPDF](https://github.com/pymupdf/PyMuPDF). Distributions must include the applicable licenses, notices, and corresponding source. Modified network deployments must provide the source access required by AGPL section 13. PyMuPDF and MuPDF are maintained by Artifex Software. [Artifex licensing](https://pymupdf.io/licensing)

---

## 2. Python Runtime Packages (`backend/requirements.txt` & `backend/requirements-ai.txt`)

Versions recorded from the clean release verification environment; the dependency manifests define installation requirements:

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
| `httpx` | `0.29.0` | BSD-3-Clause | Local inference HTTP transport and API regression tests |
| `torch` *(optional AI)* | `2.15.0` | BSD-3-Clause / Apache-2.0 / multi-permissive | Tensor runtime for IndicTrans2, BGE, Whisper |
| `transformers` *(optional AI)* | `5.24.1` | Apache-2.0 | Seq2Seq model loading for IndicTrans2 |
| `huggingface-hub` *(optional AI)* | `2.5.0` | Apache-2.0 | Explicit local cache snapshots |
| `sentence-transformers` *(optional AI)* | `5.6.0` | Apache-2.0 | Optional semantic embedding loader |
| `openai-whisper` *(optional AI)* | `20250625` | MIT | Local offline speech-to-text |
| `indictranstoolkit` *(optional AI)* | `1.1.2` | MIT | Script pre/post-processing for IndicTrans2; reviewed PR #31 commit `67d40bc3f7167565597b120fce1e46ba6cefb18d` |

---

## 3. Model Checkpoints Verified & Cached Offline

| Model / Checkpoint | License | Provider / Source | Usage in SYNORA |
| :--- | :--- | :--- | :--- |
| `prajdabre/rotary-indictrans2-en-indic-dist-200M` | **MIT** | Hugging Face (`prajdabre`, RoPE IndicTrans2 reproduction) | Default ungated local En $\rightarrow$ Indic translation checkpoint |
| `prajdabre/rotary-indictrans2-indic-en-dist-200M` | **MIT** | Hugging Face (`prajdabre`, RoPE IndicTrans2 reproduction) | Default ungated local Indic $\rightarrow$ En translation checkpoint |
| `BAAI/bge-small-en-v1.5` | **MIT** | Hugging Face (`FlagOpen` / `BAAI`) | Optional 384-dim semantic embedding model (`EMBEDDING_PROVIDER=sentence_transformers`) |
| `openai/whisper` (`base`) | **MIT** | OpenAI Whisper cache (`~/.cache/whisper`) | Optional local audio transcription (`AUDIO_PROVIDER=whisper`) |
| `en_core_web_sm` (`3.8.0`) | **MIT** | Explosion AI / spaCy | Offline English NER in IndicShield |
| `Qwen3-4B-Thinking-2507` (`qwen3:4b`, Q4_K_M) | **Apache-2.0** | [Qwen license](https://huggingface.co/Qwen/Qwen3-4B-Thinking-2507/blob/main/LICENSE) | Existing Ollama artifact reused for local generation; weights are not distributed with SYNORA |
| `Qwen3.5-9B-Uncensored-HauhauCS-Aggressive` (Q4_K_M) | **Apache-2.0**, as declared by its publisher | [HauhauCS model card](https://huggingface.co/HauhauCS/Qwen3.5-9B-Uncensored-HauhauCS-Aggressive) | Existing alternate model used for local runtime switching and inference checks; not bundled |

---

## 4. External System Binary Notice

* **FFmpeg** runs as an external process for upload checks and ForumNotes decoding. Its license depends on the installed binary build. SYNORA uses the workstation installation.
* **Ollama 0.40.18** is a separately installed HTTP inference server, [MIT licensed](https://github.com/ollama/ollama/blob/main/LICENSE). Its dependencies and model licenses retain their own terms. SYNORA does not bundle it.
* **LM Studio** is separately installed software governed by [its application terms](https://lmstudio.ai/app-terms). The [lms CLI](https://github.com/lmstudio-ai/lms/blob/main/LICENSE) has its own MIT license; this does not make the desktop application MIT licensed. SYNORA uses its loopback OpenAI-compatible API and bundles neither application nor CLI.

## 5. Retained IndicTrans2 Code

`backend/app/providers/indictrans_tokenizer.py` adapts the tokenizer from [Prajwal Dabre's Rotary IndicTrans2 checkpoint](https://huggingface.co/prajdabre/rotary-indictrans2-en-indic-dist-200M/tree/23249dd48107a6207a4ac1fba62789c884458f0f), revision `23249dd48107a6207a4ac1fba62789c884458f0f`. The model card declares MIT. This derives from [AI4Bharat IndicTrans2](https://github.com/AI4Bharat/IndicTrans2), whose MIT notice is reproduced below. SYNORA changes initialization for Transformers v5, isolates added-token state, restores input mode after decoding failures, and corrects vocabulary access and file round trips.

The model adapter loads the original configuration and Rotary architecture locally from the two revisions listed in `translation.py`; it changes v5 weight-tying metadata and reconstructs checkpoint-absent rotary buffers. Generation uses eager attention without KV caching. It does not substitute the standard IndicTrans2 architecture. The toolkit dependency retains its own MIT notice, Copyright (c) Varun Gumma.

MIT License

Copyright (c) AI4Bharat.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
