"""Metin vektörleştirme. Varsayılan: fastembed (ONNX) ile çok dilli MiniLM."""
from __future__ import annotations

import hashlib
import logging
import os
from typing import Protocol

import numpy as np

from .settings import ROOT
from .textfeat import fold

log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...

    def unload(self) -> None: ...


def _normalize(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (m / norms).astype(np.float32)


class FastEmbedEmbedder:
    def __init__(self, model: str, threads: int = 2, cache_dir: str | None = None) -> None:
        self.name = model
        self.threads = threads
        self.cache_dir = cache_dir or os.getenv("MODEL_CACHE_DIR", str(ROOT / "data" / "models"))
        self._model = None

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            log.info("Embedding modeli yükleniyor: %s", self.name)
            self._model = TextEmbedding(self.name, cache_dir=self.cache_dir, threads=self.threads)
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 384), dtype=np.float32)
        return _normalize(np.array(list(self._load().embed(texts, batch_size=32))))

    def unload(self) -> None:
        self._model = None


class HashingEmbedder:
    """Model gerektirmeyen yedek: karakter 3-gram'larının özetlenmiş (hashed) torba vektörü."""

    def __init__(self, dim: int = 512) -> None:
        self.name = f"hashing-{dim}"
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            s = f"  {fold(t)}  "
            for j in range(len(s) - 2):
                h = int.from_bytes(hashlib.md5(s[j:j + 3].encode()).digest()[:4], "little")
                out[i, h % self.dim] += 1.0
        return _normalize(out)

    def unload(self) -> None:
        pass


def make_embedder(cfg: dict) -> Embedder:
    backend = cfg.get("backend", "fastembed")
    if backend == "hashing":
        return HashingEmbedder()
    if backend == "fastembed":
        return FastEmbedEmbedder(cfg.get("model", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
                                 threads=int(cfg.get("threads", 2)))
    raise ValueError(f"Bilinmeyen embedding backend: {backend}")


def to_bytes(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype=np.float32).tobytes()


def from_bytes(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)
