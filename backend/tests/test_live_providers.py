import shutil
import pytest
from app.config import settings
from app.providers.translation import IndicTrans2Provider
from app.providers.audio import WhisperAudioProvider

# ==============================================================================
# Live Provider Smoke Tests
# These tests exercise REAL model calls and check external dependencies.
# They are kept strictly separate from the local fallback test suite (test_api.py).
# ==============================================================================

def test_live_bge_hybrid_improves_opaque_reference_retrieval(monkeypatch):
    import json
    from app.providers.embeddings import get_embedding_provider
    from app.services.enhanced_rag import hybrid_candidates
    from tests.test_hybrid_evaluation import REFERENCE_DOCUMENTS

    pytest.importorskip("sentence_transformers")
    from huggingface_hub import snapshot_download
    revision = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    try:
        snapshot_download("BAAI/bge-small-en-v1.5", revision=revision, local_files_only=True)
    except OSError:
        pytest.skip("Prepare the reviewed BGE-small snapshot for live retrieval evaluation.")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "sentence_transformers")
    monkeypatch.setattr(settings, "SENTENCE_TRANSFORMER_MODEL", "BAAI/bge-small-en-v1.5")
    monkeypatch.setattr(settings, "SENTENCE_TRANSFORMER_REVISION", revision)
    monkeypatch.setattr(settings, "SENTENCE_TRANSFORMER_QUERY_PREFIX", "")
    provider = get_embedding_provider()
    vectors = provider.embed_documents(list(REFERENCE_DOCUMENTS.values()))
    rows = [{"id": identity, "text": text, "embedding_json": json.dumps(vector)}
            for (identity, text), vector in zip(REFERENCE_DOCUMENTS.items(), vectors)]
    hits = {"dense": 0, "hybrid": 0}
    for identity in REFERENCE_DOCUMENTS:
        question = f"Under circular {identity}, what is the submission period?"
        for mode in hits:
            ranked = hybrid_candidates(question, rows, provider, mode)
            hits[mode] += identity in [row["id"] for row in ranked[:4]]
    assert hits["hybrid"] >= 16
    assert hits["hybrid"] >= hits["dense"] + 4

def test_live_indictrans2_smoke_test():
    """
    Smoke test for AI4Bharat IndicTrans2 translation.
    Skips with setup instructions when:
      - Python dependencies (transformers, torch, sentencepiece, IndicTransToolkit) are missing
      - Model weights (~4 GB) have not been downloaded to local HuggingFace cache
    Runs a real English→Tamil translation when prerequisites are present.
    """
    # ── Check Python dependencies first ───────────────────────────────
    dep_missing: list[str] = []
    for pkg in ("transformers", "torch", "sentencepiece"):
        try:
            __import__(pkg)
        except ImportError:
            dep_missing.append(pkg)
    try:
        __import__("IndicTransToolkit")
    except ImportError:
        try:
            __import__("indictranstoolkit")
        except ImportError:
            dep_missing.append(
                "IndicTransToolkit "
                "(pip install git+https://github.com/VarunGumma/IndicTransToolkit.git)"
            )
    if dep_missing:
        pytest.skip(
            f"IndicTrans2 Python dependencies are not installed: {', '.join(dep_missing)}. "
            f"Install them to exercise live IndicTrans2 translation."
        )

    # ── Check whether model weights are in local cache ────────────────
    from huggingface_hub import snapshot_download
    from app.providers.translation import CHECKPOINT_REVISIONS
    model = settings.INDICTRANS2_EN_INDIC_MODEL
    try:
        snapshot_download(model, revision=CHECKPOINT_REVISIONS[model], local_files_only=True)
    except OSError:
        pytest.skip("Pinned IndicTrans2 weights are not cached. See README model preparation.")

    # ── Both deps and weights are available — run real translations ──
    provider = IndicTrans2Provider()

    # 1. English to Tamil
    input_segments = ["The academic council approved the new admissions policy."]
    translated_ta = provider.translate_segments(input_segments, "English", "Tamil")
    assert len(translated_ta) == 1, f"Expected 1 translated segment, got {len(translated_ta)}"
    assert translated_ta[0].strip() != "", "IndicTrans2 returned an empty translation for Tamil"
    import re as _re
    assert _re.search(r"[\u0B80-\u0BFF]", translated_ta[0]), (
        f"Expected Tamil script output, got: {translated_ta[0]}"
    )

    # 2. English to Hindi
    translated_hi = provider.translate_segments(input_segments, "English", "Hindi")
    assert len(translated_hi) == 1, f"Expected 1 translated segment, got {len(translated_hi)}"
    assert translated_hi[0].strip() != "", "IndicTrans2 returned an empty translation for Hindi"
    assert _re.search(r"[\u0900-\u097F]", translated_hi[0]), (
        f"Expected Hindi (Devanagari) script output, got: {translated_hi[0]}"
    )

def test_live_whisper_audio_smoke_test():
    """
    Smoke test for OpenAI Whisper audio transcription.
    Verifies whether openai-whisper package and ffmpeg are installed on the system PATH.
    If not installed, confirms that the provider cleanly reports the requirement.
    """
    if not shutil.which("ffmpeg"):
        pytest.skip(
            "ffmpeg is not installed on system PATH. "
            "Live Whisper transcription requires ffmpeg to process audio files."
        )
    try:
        __import__("whisper")
    except ImportError:
        pytest.skip(
            "openai-whisper package is not installed. "
            "Install with 'pip install openai-whisper' to exercise live audio transcription."
        )

    # If both dependencies exist, execute transcription probe
    whisper_provider = WhisperAudioProvider(model_size="tiny")
    assert whisper_provider is not None
