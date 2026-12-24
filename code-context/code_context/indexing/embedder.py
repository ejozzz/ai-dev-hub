"""sentence-transformers wrapper (spec §6, Addendum A.3).

Loads the model lazily. If sentence-transformers/torch are unavailable, the
Embedder reports available=False and callers skip vector embedding (search then
falls back to FTS5 lexical only). Dimension is probed and used for the vec0 guard.
"""

from __future__ import annotations

import logging
import struct

logger = logging.getLogger(__name__)

# Process-wide cache of loaded models keyed by (model_name, device). Loading a
# SentenceTransformer is expensive (~seconds + disk/HF probe); reuse it across
# Embedder instances (e.g. full_index + incremental_sync, or multi-repo serving).
_MODEL_CACHE: dict[tuple[str, str], object] = {}
_DIM_CACHE: dict[tuple[str, str], int] = {}


class Embedder:
    def __init__(self, model_name: str, device: str = "cpu",
                 batch_size: int = 64, normalize: bool = True) -> None:
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.normalize = normalize
        self._model = None
        self._dim: int | None = None
        self._tried = False

    @property
    def available(self) -> bool:
        self._ensure()
        return self._model is not None

    @property
    def loaded(self) -> bool:
        """True only if the model is already loaded — never triggers a load."""
        return self._model is not None

    @property
    def dim(self) -> int | None:
        self._ensure()
        return self._dim

    def _ensure(self) -> None:
        if self._tried:
            return
        self._tried = True

        key = (self.model_name, self.device)
        if key in _MODEL_CACHE:
            self._model = _MODEL_CACHE[key]
            self._dim = _DIM_CACHE.get(key)
            return

        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except ImportError:
            logger.warning(
                "sentence-transformers not installed; vector embeddings disabled "
                "(lexical FTS5 search still works)."
            )
            return
        try:
            model = SentenceTransformer(self.model_name, device=self.device)
            # method renamed across sentence-transformers versions
            get_dim = getattr(model, "get_embedding_dimension", None) or \
                model.get_sentence_embedding_dimension
            self._model = model
            self._dim = int(get_dim())
            _MODEL_CACHE[key] = model
            _DIM_CACHE[key] = self._dim
        except Exception as exc:  # noqa: BLE001 — model load can fail many ways
            logger.warning("Failed to load embedder model %s: %s", self.model_name, exc)
            self._model = None

    def encode(self, texts: list[str]) -> list[bytes] | None:
        """Encode texts to float32 little-endian byte blobs for sqlite-vec.

        Returns None if the embedder is unavailable.
        """
        self._ensure()
        if self._model is None:
            return None
        if not texts:
            return []
        vecs = self._model.encode(
            texts,
            batch_size=self.batch_size,
            normalize_embeddings=self.normalize,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        out: list[bytes] = []
        for v in vecs:
            out.append(struct.pack(f"<{len(v)}f", *[float(x) for x in v]))
        return out

    def encode_one(self, text: str) -> bytes | None:
        res = self.encode([text])
        return res[0] if res else None
