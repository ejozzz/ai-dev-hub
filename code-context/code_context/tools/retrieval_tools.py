"""Retrieval tool wrappers (spec §11). Thin adapters over retrieval.search + router."""

from __future__ import annotations

import sqlite3

from ..config import Config
from ..indexing.embedder import Embedder
from ..retrieval import router as rt
from ..retrieval.search import search_code as _search_code


def search_code(conn: sqlite3.Connection, embedder: Embedder, query: str,
                cfg: Config, top_k: int | None = None) -> dict:
    route = rt.route(conn, query)
    results = _search_code(conn, embedder, query, cfg=cfg, top_k=top_k)
    return {"query": query, "route": route, "results": results, "count": len(results)}
