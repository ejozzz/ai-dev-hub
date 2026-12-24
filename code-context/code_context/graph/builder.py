"""Build a NetworkX DiGraph from the edges table + cache it (spec §9).

Nodes = symbol ids (with file/name/kind attrs). Edges carry `kind`. The graph is
pickled to <repo_root>/.code-context/graph_cache.pkl with a version tag = max edge id.
After building, PageRank is computed and persisted to symbols.pagerank_score.
"""

from __future__ import annotations

import logging
import pickle
import sqlite3
from pathlib import Path

import networkx as nx

from ..db import connection as db
from .pagerank import compute_and_store_pagerank

logger = logging.getLogger(__name__)


def graph_cache_path(repo_root: Path) -> Path:
    return repo_root / ".code-context" / "graph_cache.pkl"


def build_graph(conn: sqlite3.Connection) -> nx.DiGraph:
    g = nx.DiGraph()
    for r in conn.execute(
        "SELECT id, name, qualified_name, kind, file_id, pagerank_score FROM symbols"
    ):
        g.add_node(
            r["id"],
            name=r["name"],
            qualified_name=r["qualified_name"],
            kind=r["kind"],
            file_id=r["file_id"],
            pagerank=r["pagerank_score"],
        )
    for r in conn.execute(
        "SELECT src_symbol_id, dst_symbol_id, kind FROM edges "
        "WHERE src_symbol_id IS NOT NULL AND dst_symbol_id IS NOT NULL"
    ):
        g.add_edge(r["src_symbol_id"], r["dst_symbol_id"], kind=r["kind"])
    return g


def _max_edge_id(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(MAX(id), 0) FROM edges").fetchone()
    return int(row[0])


def build_and_cache(conn: sqlite3.Connection, repo_root: Path) -> nx.DiGraph:
    g = build_graph(conn)
    compute_and_store_pagerank(conn, g)
    # refresh node pagerank attrs after storing
    for r in conn.execute("SELECT id, pagerank_score FROM symbols"):
        if g.has_node(r["id"]):
            g.nodes[r["id"]]["pagerank"] = r["pagerank_score"]

    cache = graph_cache_path(repo_root)
    cache.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": _max_edge_id(conn), "graph": g}
    with open(cache, "wb") as fh:
        pickle.dump(payload, fh, protocol=pickle.HIGHEST_PROTOCOL)
    logger.debug("graph cached: %d nodes, %d edges", g.number_of_nodes(), g.number_of_edges())
    return g


def load_graph(conn: sqlite3.Connection, repo_root: Path) -> nx.DiGraph:
    """Load cached graph if fresh; otherwise rebuild."""
    cache = graph_cache_path(repo_root)
    if cache.is_file():
        try:
            with open(cache, "rb") as fh:
                payload = pickle.load(fh)
            if payload.get("version") == _max_edge_id(conn):
                return payload["graph"]
        except (pickle.PickleError, EOFError, KeyError):
            pass
    return build_and_cache(conn, repo_root)
