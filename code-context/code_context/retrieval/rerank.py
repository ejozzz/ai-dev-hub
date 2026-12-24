"""Repo-aware rerank signals (spec §7.3).

score = rrf_score
      + 0.25 * log1p(symbol_pagerank_scaled)
      + 0.15 * recency_score           # exp(-age_days/180) from file mtime
      - 0.10 * is_test_file            # tests rank lower for "how does X work"
      + 0.20 * path_relevance          # path token overlap with query terms
"""

from __future__ import annotations

import math
import re
import sqlite3
import time

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_TEST_HINT = re.compile(r"(^|/)(tests?|__tests__|spec)(/|$)|(_test|\.test|\.spec)\.", re.I)


def _query_tokens(query: str) -> set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(query)}


def _path_relevance(path: str, qtokens: set[str]) -> float:
    if not qtokens:
        return 0.0
    ptokens = {t.lower() for t in _TOKEN_RE.findall(path)}
    if not ptokens:
        return 0.0
    overlap = len(ptokens & qtokens)
    return overlap / len(qtokens)


def _recency(mtime: float | None, now: float) -> float:
    if not mtime:
        return 0.0
    age_days = max(0.0, (now - mtime) / 86400.0)
    return math.exp(-age_days / 180.0)


def rerank(
    conn: sqlite3.Connection,
    fused: dict[int, float],
    query: str,
    *,
    limit: int,
) -> list[dict]:
    """Turn fused chunk scores into ranked result rows (one per best chunk/symbol)."""
    if not fused:
        return []
    qtokens = _query_tokens(query)
    now = time.time()

    # Gather chunk -> symbol/file metadata in one pass.
    chunk_ids = list(fused.keys())
    placeholders = ",".join("?" * len(chunk_ids))
    rows = conn.execute(
        f"""
        SELECT c.id AS chunk_id, c.chunk_index, c.text,
               s.id AS symbol_id, s.name, s.qualified_name, s.kind,
               s.line_start, s.line_end, s.pagerank_score, s.signature,
               f.path, f.mtime
        FROM chunks c
        JOIN symbols s ON s.id = c.symbol_id
        JOIN files f ON f.id = c.file_id
        WHERE c.id IN ({placeholders})
        """,
        chunk_ids,
    ).fetchall()

    # Normalize RRF to [0, 1] so it is the dominant term and the §7.3 boosts act as
    # smaller tie-breakers rather than overwhelming relevance. (Raw RRF values are
    # ~0.016–0.033, which auxiliary signals would otherwise drown out.)
    rrf_values = [fused.get(r["chunk_id"], 0.0) for r in rows] or [0.0]
    rrf_max = max(rrf_values) or 1.0

    # Keep the best-scoring chunk per symbol.
    best_by_symbol: dict[int, dict] = {}
    for r in rows:
        rrf_norm = fused.get(r["chunk_id"], 0.0) / rrf_max  # 0..1
        is_test = 1.0 if _TEST_HINT.search(r["path"]) else 0.0
        pr = r["pagerank_score"] or 0.0
        # pagerank scaled to ~0..1 via log1p, then weighted small.
        pr_norm = math.log1p(pr * 1000.0) / math.log1p(1000.0)
        score = (
            1.00 * rrf_norm
            + 0.15 * pr_norm
            + 0.05 * _recency(r["mtime"], now)
            - 0.10 * is_test
            + 0.20 * _path_relevance(r["path"], qtokens)
        )
        sid = r["symbol_id"]
        prev = best_by_symbol.get(sid)
        if prev is None or score > prev["score"]:
            best_by_symbol[sid] = {
                "path": r["path"],
                "line_start": r["line_start"],
                "line_end": r["line_end"],
                "symbol": r["qualified_name"],
                "kind": r["kind"],
                "snippet": (r["signature"] or r["text"] or "").strip()[:400],
                "score": round(score, 4),
                "symbol_id": sid,
            }

    ranked = sorted(best_by_symbol.values(), key=lambda d: d["score"], reverse=True)
    return ranked[:limit]
