"""PageRank scoring (spec §9, §7.3). aider-style centrality over the call graph."""

from __future__ import annotations

import sqlite3

import networkx as nx


def compute_pagerank(g: nx.DiGraph, alpha: float = 0.85) -> dict[int, float]:
    if g.number_of_nodes() == 0:
        return {}
    try:
        return nx.pagerank(g, alpha=alpha)
    except nx.PowerIterationFailedConvergence:
        return nx.pagerank(g, alpha=alpha, max_iter=200, tol=1e-4)
    except (ImportError, ModuleNotFoundError):
        # numpy/scipy unavailable — use the pure-python power iteration.
        return _pagerank_python(g, alpha=alpha)


def _pagerank_python(g: nx.DiGraph, alpha: float = 0.85, max_iter: int = 100,
                     tol: float = 1.0e-6) -> dict[int, float]:
    """Dependency-free PageRank power iteration (fallback when numpy is absent)."""
    n = g.number_of_nodes()
    if n == 0:
        return {}
    nodes = list(g.nodes())
    x = {node: 1.0 / n for node in nodes}
    out_deg = {node: g.out_degree(node) for node in nodes}
    dangling = [node for node in nodes if out_deg[node] == 0]
    for _ in range(max_iter):
        xlast = x
        x = dict.fromkeys(nodes, 0.0)
        danglesum = alpha * sum(xlast[d] for d in dangling)
        for node in nodes:
            for _, nbr in g.out_edges(node):
                x[nbr] += alpha * xlast[node] / out_deg[node]
        for node in nodes:
            x[node] += danglesum / n + (1.0 - alpha) / n
        err = sum(abs(x[node] - xlast[node]) for node in nodes)
        if err < n * tol:
            break
    return x


def compute_and_store_pagerank(conn: sqlite3.Connection, g: nx.DiGraph, alpha: float = 0.85) -> None:
    scores = compute_pagerank(g, alpha=alpha)
    if not scores:
        return
    conn.executemany(
        "UPDATE symbols SET pagerank_score=? WHERE id=?",
        [(float(score), sid) for sid, score in scores.items()],
    )
    conn.commit()
