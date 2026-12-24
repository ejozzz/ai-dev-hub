"""Query router (spec §7.1, Addendum A.4 precedence — top to bottom, first match wins)."""

from __future__ import annotations

import re
import sqlite3

_IDENT_RE = re.compile(r"^[A-Za-z_][\w.]*$")

_GRAPH_PHRASES = (
    "who calls", "where is", "references to", "callers of", "callees of",
    "call chain", "impact of", "what breaks",
)
_EXPLAIN_PHRASES = ("how does", "explain", "walk me through")

# Routes
SYMBOLS = "symbols"
GRAPH = "graph"
HYBRID = "hybrid"
HYBRID_GRAPH = "hybrid_graph"


def _symbol_exists(conn: sqlite3.Connection, token: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM symbols WHERE name=? OR qualified_name=? LIMIT 1",
        (token, token),
    ).fetchone()
    return row is not None


def route(conn: sqlite3.Connection, query: str) -> str:
    q = query.strip()
    low = q.lower()

    # 1. graph-intent phrases
    if any(low.startswith(p) for p in _GRAPH_PHRASES):
        return GRAPH
    # 2. explanation phrases
    if any(low.startswith(p) for p in _EXPLAIN_PHRASES):
        return HYBRID_GRAPH
    # 3. identifier-like AND (has dot OR is a known symbol)
    if _IDENT_RE.match(q) and ("." in q or _symbol_exists(conn, q)):
        return SYMBOLS
    # 4. fallback
    return HYBRID
