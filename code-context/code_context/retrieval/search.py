"""Hybrid search orchestration (spec §7.2): vector + BM25 -> RRF -> rerank."""

from __future__ import annotations

import sqlite3

from ..config import Config
from ..indexing.embedder import Embedder
from . import bm25, fusion, vector
from .rerank import rerank


def search_code(
    conn: sqlite3.Connection,
    embedder: Embedder,
    query: str,
    *,
    cfg: Config,
    top_k: int | None = None,
) -> list[dict]:
    top_k = top_k or cfg.retrieval.top_k
    vec_hits = vector.knn(conn, embedder, query, k=cfg.retrieval.vec_candidates)
    bm25_hits = bm25.search(conn, query, k=cfg.retrieval.bm25_candidates)
    fused = fusion.rrf_fuse([vec_hits, bm25_hits])
    return rerank(conn, fused, query, limit=top_k)
