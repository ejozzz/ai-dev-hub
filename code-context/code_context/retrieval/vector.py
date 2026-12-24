"""Vector kNN via sqlite-vec (spec §7.2).

Returns (chunk_id, score) with higher = better. Requires the embedder to produce
a query vector and the sqlite-vec extension to be loaded.
"""

from __future__ import annotations

import sqlite3

from ..db import connection as db
from ..indexing.embedder import Embedder


def knn(conn: sqlite3.Connection, embedder: Embedder, query: str, k: int = 24) -> list[tuple[int, float]]:
    if not db.has_vec(conn) or not embedder.available:
        return []
    qvec = embedder.encode_one(query)
    if qvec is None:
        return []
    try:
        rows = conn.execute(
            "SELECT rowid AS chunk_id, distance FROM chunk_vec "
            "WHERE embedding MATCH ? AND k = ? ORDER BY distance",
            (qvec, k),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    # distance: lower = closer. Convert to similarity score (higher = better).
    return [(r["chunk_id"], 1.0 / (1.0 + float(r["distance"]))) for r in rows]
