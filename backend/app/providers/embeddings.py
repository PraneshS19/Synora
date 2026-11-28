from abc import ABC, abstractmethod
import threading
import numpy as np
from app.config import settings

_EMBEDDER_CACHE: dict[str, "EmbeddingProvider"] = {}
_EMBEDDER_LOCK = threading.Lock()


class EmbeddingProvider(ABC):
    provider_name: str = "base"
    model_name: str = "base"
    dimension: int = 0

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
        if target_model != "BAAI/bge-small-en-v1.5":
            raise ValueError("Semantic embeddings require the supported pinned BGE-small checkpoint.")
        device = "cpu"
        try:
            import torch
            if torch.cuda.is_available():
                device = "cuda"
        except Exception:
            device = "cpu"

        try:
            self._model = SentenceTransformer(
                target_model, device=device, local_files_only=True, trust_remote_code=False,
                revision="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
                model_kwargs={"attn_implementation": "eager"},
            )
        except Exception as exc:
            raise RuntimeError(
                f"Local weights for '{target_model}' were not found in the HuggingFace cache. "
                f"Pre-download them or set EMBEDDING_PROVIDER=local. ({exc})"
            ) from exc

        self.provider_name = "sentence_transformers"
        self.model_name = target_model
        dim_fn = getattr(self._model, "get_embedding_dimension", None) or getattr(
            self._model, "get_sentence_embedding_dimension", None
        )
        self.dimension = int((dim_fn() if dim_fn else None) or 384)

    def embed_query(self, text: str) -> list[float]:
        vec = self._model.encode([text], normalize_embeddings=True)[0]
        return vec.tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vecs = self._model.encode(texts, batch_size=32, normalize_embeddings=True)
        return [v.tolist() for v in vecs]


def get_embedding_provider() -> EmbeddingProvider:
    provider_name = settings.EMBEDDING_PROVIDER.lower()
    if provider_name == "local":
        with _EMBEDDER_LOCK:
            if "local" not in _EMBEDDER_CACHE:
                _EMBEDDER_CACHE["local"] = LocalEmbeddingProvider()
            return _EMBEDDER_CACHE["local"]
    elif provider_name in ("sentence_transformers", "bge-small", "bge"):
        key = f"st:{settings.SENTENCE_TRANSFORMER_MODEL}"
        with _EMBEDDER_LOCK:
            if key not in _EMBEDDER_CACHE:
                _EMBEDDER_CACHE[key] = SentenceTransformersEmbeddingProvider(settings.SENTENCE_TRANSFORMER_MODEL)
            return _EMBEDDER_CACHE[key]
    else:
        raise ValueError(
            f"Unknown EMBEDDING_PROVIDER: '{provider_name}'. Supported: 'local', 'sentence_transformers'."
        )
