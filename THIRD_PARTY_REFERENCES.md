# Third-Party Open-Source References and Licenses

This document records the external open-source libraries and reference implementations evaluated for **SYNORA**, including verification status, licensing terms, compatibility assessment, and attribution.

---

## 1. Core Libraries Integrated in SYNORA

| Component | Package / Project | Source | License | Role in SYNORA |
| :--- | :--- | :--- | :--- | :--- |
| **Web API** | FastAPI & Starlette | https://github.com/fastapi/fastapi | MIT | Local REST API framework and request validation |
| **Data Schemas** | Pydantic v2 | https://github.com/pydantic/pydantic | MIT | Typed request/response schema validation |
| **Diff Algorithm** | Python `difflib` (`SequenceMatcher`) | https://github.com/python/cpython | PSF License | Deterministic block-level, move, and word-level text comparison in **ChangeLens** |
| **PDF Extraction** | `pypdf` | https://github.com/py-pdf/pypdf | BSD-3-Clause | PDF text extraction, page enumeration, and encryption detection |
| **PDF Redaction & Rendering** | `PyMuPDF` (`pymupdf`) | https://github.com/pymupdf/PyMuPDF | **AGPL-3.0** / Commercial | True PDF text-stream redaction (`add_redact_annot`, `apply_redactions`), pixel redaction on scanned PDFs, metadata scrubbing, and verification extraction |
| **DOCX Processing** | `python-docx` | https://github.com/python-openxml/python-docx | MIT | Structured DOCX extraction, multi-run formatting-preserving redaction, and institutional report generation |
| **Safe XML Parsing** | `defusedxml` | https://github.com/tiran/defusedxml | PSF License | Defensive XML handling dependency |
| **PII Detection Framework** | Microsoft Presidio (`presidio-analyzer`) | https://github.com/microsoft/presidio | MIT | Local NER integration layer for contextual person and location detection in **IndicShield** |
| **Local NLP / NER** | `spaCy` (`en_core_web_sm`) | https://github.com/explosion/spaCy | MIT | Offline English named-entity recognition model |
| **Local OCR (Pure-Pip)** | `rapidocr-onnxruntime` | https://github.com/RapidAI/RapidOCR | Apache-2.0 | Offline ONNX OCR fallback for scanned image-only PDFs on Windows/Linux without external binaries |
| **Local OCR (System Binary)** | Tesseract / `pytesseract` | https://github.com/tesseract-ocr/tesseract | Apache-2.0 | Optional OCR backend when `tesseract` is installed on system `PATH` |
| **Vector Search** | `scikit-learn` & `numpy` | https://github.com/scikit-learn/scikit-learn | BSD-3-Clause | Default offline 256-dim character n-gram hashing embeddings in **Institutional RAG** |
| **Optional Semantic Embeddings** | `sentence-transformers` (`BAAI/bge-small-en-v1.5`) | https://github.com/UKPLab/sentence-transformers | Apache-2.0 / MIT | Optional local 384-dim semantic embedding model (`EMBEDDING_PROVIDER=sentence_transformers`) |
| **Optional Neural MT** | AI4Bharat IndicTrans2 / `prajdabre/rotary-indictrans2-*` | https://github.com/AI4Bharat/IndicTrans2 | MIT | Optional local English $\leftrightarrow$ Indic neural translation (`TRANSLATION_PROVIDER=indictrans2`) |
| **Optional Audio STT** | OpenAI Whisper (`base`) | https://github.com/openai/whisper | MIT | Optional local speech-to-text with segment timestamps (`AUDIO_PROVIDER=whisper`) |

---

## 2. Evaluated References Not Adopted as Dependencies

1. **`Liljedahladvisory/doccompare` (`DocCompare LLT`)**
   - **Evaluation**: Verified as a proprietary commercial macOS desktop application (10-day trial, commercial license required), not a cross-platform open-source Python library.
   - **Decision**: Excluded. ChangeLens implements a deterministic comparison pipeline using Python `difflib.SequenceMatcher`, `python-docx`, and `pypdf`/`PyMuPDF`.

2. **`ssibb/PDF-Diff-Viewer`**
   - **Evaluation**: Desktop Tkinter + PyMuPDF visual PDF utility without a formal OSI license declaration in the repository root and coupled to GUI rendering rather than structured institutional comparison.
   - **Decision**: Excluded as a dependency; side-by-side layout concepts informed the ChangeLens workspace design.

3. **`54TYAM/pii-redaction-tool`**
   - **Evaluation**: Could not be verified as a maintained, permissively licensed package in public Python/GitHub registries.
   - **Decision**: Excluded. IndicShield's 4-layer detection, Verhoeff/Luhn validation, and redaction pipeline were independently implemented on top of Microsoft Presidio, spaCy, PyMuPDF, and `python-docx`.

---

## 3. Licensing & Redistribution Notes

* **Upstream Repository License**: SYNORA currently does not carry a project-wide `LICENSE` file in source control (`"private": true` in `package.json`). See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for verified per-package and model checkpoint licenses.
* **PyMuPDF (`AGPL-3.0`)**: `pymupdf` (`v2.2`) is licensed under GNU AGPL-3.0 (or a commercial license from Artifex). Any redistribution or hosted network deployment of SYNORA with `pymupdf` enabled must comply with AGPL-3.0 source-disclosure obligations or obtain a commercial license.
* **No Proprietary Cloud Runtime Dependencies**: No Gemini SDK, Google Generative AI, Vertex AI, or mandatory external paid APIs are used anywhere in SYNORA.
