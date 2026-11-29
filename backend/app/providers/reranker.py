"""Optional, explicitly configured local sequence-classification reranker."""

import json
from pathlib import Path
import re
import threading

import numpy as np

from app.config import settings

_LOCK = threading.Lock()
_MODEL = None
_IDENTITY = None


def rerank(query: str, passages: list[dict]) -> tuple[list[dict], str | None]:
    global _MODEL, _IDENTITY
    if not settings.RERANKER_MODEL:
        return passages, None
    if not re.fullmatch(r"[a-f0-9]{40}", settings.RERANKER_REVISION):
        return passages, "Reranking skipped: configure an exact reviewed model revision."
    try:
        from huggingface_hub import snapshot_download
        from sentence_transformers import CrossEncoder

        identity = (settings.RERANKER_MODEL, settings.RERANKER_REVISION)
        with _LOCK:
            if _IDENTITY != identity:
                snapshot = Path(snapshot_download(identity[0], revision=identity[1], local_files_only=True))
                config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
                if not any(name.endswith("ForSequenceClassification") for name in config.get("architectures", [])):
                    raise ValueError("This is not a sequence-classification model.")
                _MODEL = CrossEncoder(str(snapshot), device="cpu", trust_remote_code=False, local_files_only=True)
                _IDENTITY = identity
            scores = np.asarray(_MODEL.predict([(query, row["text"]) for row in passages])).reshape(-1)
            if len(scores) != len(passages) or not np.isfinite(scores).all():
                raise ValueError("Invalid reranker scores.")
            ranked = sorted(zip(scores, passages), key=lambda pair: (-float(pair[0]), pair[1]["id"]))
            return [row for _, row in ranked], None
    except (ImportError, OSError, ValueError, RuntimeError):
        return passages, "Reranking unavailable; hybrid ranking was retained."
