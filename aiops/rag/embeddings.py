import hashlib
import re
from abc import ABC, abstractmethod

import numpy as np

TOKEN_RE = re.compile(r"[a-zA-Z0-9_./:-]+")


class BaseEmbedder(ABC):
    """Interface for local dense text embeddings."""

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return L2-normalized embedding vectors for a batch of texts."""

    def embed_query(self, query: str) -> list[float]:
        return self.embed_texts([query])[0]


class FastEmbedder(BaseEmbedder):
    """Zero-cost local ONNX embedder powered by fastembed (no Docker, no API calls)."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors: list[list[float]] = []
        for vec in model.embed(texts):
            arr = np.asarray(vec, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            if norm > 0:
                arr = arr / norm
            vectors.append(arr.tolist())
        return vectors


class HashEmbedder(BaseEmbedder):
    """Lightweight deterministic feature-hashing embedder for fast offline unit tests."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = [t.lower() for t in TOKEN_RE.findall(text)]
        for tok in tokens:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            val = int.from_bytes(digest, "little")
            idx = val % self.dim
            sign = 1.0 if (val >> 8) % 2 == 0 else -1.0
            vec[idx] += sign
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec = vec / norm
        return vec.tolist()

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


_EMBEDDER_CACHE: dict[tuple[str, str], BaseEmbedder] = {}


def get_embedder(
    backend: str = "fastembed", model_name: str = "BAAI/bge-small-en-v1.5"
) -> BaseEmbedder:
    key = (backend.lower(), model_name)
    if key not in _EMBEDDER_CACHE:
        if key[0] == "hash":
            _EMBEDDER_CACHE[key] = HashEmbedder()
        else:
            _EMBEDDER_CACHE[key] = FastEmbedder(model_name=model_name)
    return _EMBEDDER_CACHE[key]
