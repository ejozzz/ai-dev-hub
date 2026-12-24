"""Lexical search via SQLite FTS5 (Addendum A.2).

Module name kept for API stability; internals use FTS5 bm25() ranking.
Returns (chunk_id, score) with higher = better (we negate FTS5's lower-is-better).
"""

from __future__ import annotations

import re
import sqlite3

# FTS5 MATCH treats many chars as operators; sanitize the query into a simple
# OR/AND of quoted terms to avoid syntax errors on arbitrary NL input.
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _to_match_query(query: str) -> str:
    tokens = _TOKEN_RE.findall(query)
    if not tokens:
        return ""
    # quote each token; OR them so partial matches still rank.
    return " OR ".join(f'"{t}"' for t in tokens)


def search(conn: sqlite3.Connection, query: str, k: int = 24) -> list[tuple[int, float]]:
    match = _to_match_query(query)
    if not match:
        return []
    try:
        rows = conn.execute(
            "SELECT rowid AS chunk_id, bm25(chunk_fts) AS score "
            "FROM chunk_fts WHERE chunk_fts MATCH ? ORDER BY score LIMIT ?",
            (match, k),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    # bm25() returns lower=better; negate so higher=better for downstream fusion.
    return [(r["chunk_id"], -float(r["score"])) for r in rows]
