"""Reciprocal Rank Fusion (spec §7.2)."""

from __future__ import annotations

RRF_K = 60


def rrf_fuse(rankings: list[list[tuple[int, float]]], k: int = RRF_K) -> dict[int, float]:
    """Fuse multiple ranked lists of (chunk_id, score) into RRF scores.

    Each list is assumed already sorted best-first. Returns chunk_id -> rrf_score.
    """
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, (chunk_id, _score) in enumerate(ranking, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return fused
