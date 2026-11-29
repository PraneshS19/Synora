from abc import ABC, abstractmethod
import hashlib
import json
from pathlib import Path
import re
import threading
import numpy as np
from app.config import settings

_EMBEDDER_CACHE: dict[str, "EmbeddingProvider"] = {}
_EMBEDDER_LOCK = threading.Lock()


class EmbeddingProvider(ABC):
    provider_name: str = "base"
    model_name: str = "base"
    dimension: int = 0
    revision: str = ""
    query_prefix: str = ""

    @property
    def fingerprint(self) -> str:
        return json.dumps({"model": self.model_name, "revision": self.revision,
                           "dimension": self.dimension, "normalized": True,
                           "query_prefix": self.query_prefix,
                           "prompts": getattr(self, "prompts", {})}, sort_keys=True)

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        pass

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        pass


class LocalEmbeddingProvider(EmbeddingProvider):
    """
    Local TF-IDF & character n-gram embedding engine using scikit-learn.
    Operates 100% offline without external network or heavy weights.
    Suitable for local development and multilingual string matching.
    """
    def __init__(self, n_features: int = 256):
        from sklearn.feature_extraction.text import HashingVectorizer
        self.provider_name = "local"
        self.dimension = n_features
        self.model_name = f"local-hashing-{n_features}"
        self.vectorizer = HashingVectorizer(
            n_features=n_features,
            alternate_sign=False,
            ngram_range=(1, 3),
            analyzer="char_wb"
        )

    def embed_query(self, text: str) -> list[float]:
        matrix = self.vectorizer.transform([text])
        vec = matrix.toarray()[0]
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec = vec / norm
        return vec.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        matrix = self.vectorizer.transform(texts)
        arr = matrix.toarray()
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        normalized = arr / norms
        return normalized.tolist()


class SentenceTransformersEmbeddingProvider(EmbeddingProvider):
    """
    Optional local semantic embedding provider via sentence-transformers
    (e.g., BAAI/bge-small-en-v1.5 or all-MiniLM-L6-v2).
    Loads lazily from local HuggingFace cache without downloading at boot.
    """
    def __init__(self, model_name: str | None = None):
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "Semantic embedding provider requires 'sentence-transformers'. "
                "Install it or set EMBEDDING_PROVIDER=local."
            ) from exc

        target_model = model_name or settings.SENTENCE_TRANSFORMER_MODEL
        revision = settings.SENTENCE_TRANSFORMER_REVISION or (
            "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a" if target_model == "BAAI/bge-small-en-v1.5" else "")
        if not re.fullmatch(r"[a-f0-9]{40}", revision):
            raise ValueError("Configure an exact reviewed Sentence Transformers revision.")

        try:
            from huggingface_hub import snapshot_download

            snapshot = Path(snapshot_download(target_model, revision=revision, local_files_only=True))
            modules = json.loads((snapshot / "modules.json").read_text(encoding="utf-8"))
            allowed = {"sentence_transformers.models." + name for name in
                       ("Transformer", "Pooling", "Normalize", "Dense", "WeightedLayerPooling")}
            if not modules or not any(m.get("type") == "sentence_transformers.models.Pooling" for m in modules):
                raise ValueError("A supported sentence-pooling pipeline is required.")
            for module in modules:
                if module.get("type") not in allowed or not (snapshot / module.get("path", "")).resolve().is_relative_to(snapshot.resolve()):
                    raise ValueError("Custom or external embedding modules are not permitted.")
            self._model = SentenceTransformer(
                str(snapshot), device="cpu", local_files_only=True, trust_remote_code=False,
                model_kwargs={"attn_implementation": "eager"},
            )
        except Exception as exc:
            raise RuntimeError(
                "The configured embedding snapshot is unavailable or incompatible locally. "
                "Prepare the reviewed snapshot explicitly or select EMBEDDING_PROVIDER=local."
            ) from exc

        self.provider_name = "sentence_transformers"
        self.model_name = target_model
        self.revision = revision
        self.query_prefix = settings.SENTENCE_TRANSFORMER_QUERY_PREFIX
        self.prompts = dict(getattr(self._model, "prompts", {}))
        dim_fn = getattr(self._model, "get_embedding_dimension", None) or getattr(
            self._model, "get_sentence_embedding_dimension", None
        )
        dimension = dim_fn() if dim_fn else None
        if not isinstance(dimension, int) or dimension < 1:
            raise ValueError("The embedding pipeline did not expose a valid vector dimension.")
        self.dimension = dimension

    def embed_query(self, text: str) -> list[float]:
        if self.query_prefix:
            vec = self._model.encode([self.query_prefix + text], prompt="", normalize_embeddings=True)[0]
        else:
            vec = self._model.encode_query([text], normalize_embeddings=True)[0]
        return vec.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vecs = self._model.encode_document(texts, batch_size=32, normalize_embeddings=True)
        return [v.tolist() for v in vecs]


def get_embedding_provider() -> EmbeddingProvider:
    provider_name = settings.EMBEDDING_PROVIDER.lower()
    if provider_name == "local":
        with _EMBEDDER_LOCK:
            if "local" not in _EMBEDDER_CACHE:
                _EMBEDDER_CACHE["local"] = LocalEmbeddingProvider()
            return _EMBEDDER_CACHE["local"]
    elif provider_name in ("sentence_transformers", "bge-small", "bge"):
        key = "st:" + hashlib.sha256(repr((settings.SENTENCE_TRANSFORMER_MODEL,
            settings.SENTENCE_TRANSFORMER_REVISION, settings.SENTENCE_TRANSFORMER_QUERY_PREFIX)).encode()).hexdigest()
        with _EMBEDDER_LOCK:
            if key not in _EMBEDDER_CACHE:
                # Keep one owned semantic model; in-flight callers retain their
                # own references. No external inference-server model is unloaded.
                for old_key in list(_EMBEDDER_CACHE):
                    if old_key.startswith("st:"):
                        del _EMBEDDER_CACHE[old_key]
                _EMBEDDER_CACHE[key] = SentenceTransformersEmbeddingProvider(settings.SENTENCE_TRANSFORMER_MODEL)
            return _EMBEDDER_CACHE[key]
    else:
        raise ValueError(
            f"Unknown EMBEDDING_PROVIDER: '{provider_name}'. Supported: 'local', 'sentence_transformers'."
        )
