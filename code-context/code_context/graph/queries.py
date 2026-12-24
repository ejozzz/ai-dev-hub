"""Graph query implementations (spec §9, §11).

All functions take an open (read-only is fine) connection and the repo_root so the
cached NetworkX graph can be loaded/rebuilt. Results are plain dicts ready for JSON.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import networkx as nx

from .builder import load_graph


def _symbol_ids_by_name(conn: sqlite3.Connection, name: str) -> list[int]:
    rows = conn.execute(
        "SELECT id FROM symbols WHERE name=? OR qualified_name=? "
        "ORDER BY pagerank_score DESC",
        (name, name),
    ).fetchall()
    return [r["id"] for r in rows]


def _symbol_payload(conn: sqlite3.Connection, sid: int) -> dict | None:
    r = conn.execute(
        "SELECT s.id, s.name, s.qualified_name, s.kind, s.line_start, s.line_end, "
        "s.pagerank_score, f.path "
        "FROM symbols s JOIN files f ON f.id=s.file_id WHERE s.id=?",
        (sid,),
    ).fetchone()
    if r is None:
        return None
    return {
        "symbol_id": r["id"],
        "name": r["name"],
        "qualified_name": r["qualified_name"],
        "kind": r["kind"],
        "path": r["path"],
        "line_start": r["line_start"],
        "line_end": r["line_end"],
        "pagerank": round(r["pagerank_score"], 6),
    }


def callers_of(conn: sqlite3.Connection, repo_root: Path, symbol_name: str) -> list[dict]:
    """Symbols that call `symbol_name` (predecessors via calls edges)."""
    g = load_graph(conn, repo_root)
    targets = _symbol_ids_by_name(conn, symbol_name)
    seen: set[int] = set()
    out: list[dict] = []
    for t in targets:
        if not g.has_node(t):
            continue
        for pred in g.predecessors(t):
            if g[pred][t].get("kind") in ("calls", "references") and pred not in seen:
                seen.add(pred)
                p = _symbol_payload(conn, pred)
                if p:
                    out.append(p)
    out.sort(key=lambda d: d["pagerank"], reverse=True)
    return out


def callees_of(conn: sqlite3.Connection, repo_root: Path, symbol_name: str) -> list[dict]:
    """Symbols called by `symbol_name` (successors via calls edges)."""
    g = load_graph(conn, repo_root)
    sources = _symbol_ids_by_name(conn, symbol_name)
    seen: set[int] = set()
    out: list[dict] = []
    for s in sources:
        if not g.has_node(s):
            continue
        for succ in g.successors(s):
            if g[s][succ].get("kind") in ("calls", "references") and succ not in seen:
                seen.add(succ)
                p = _symbol_payload(conn, succ)
                if p:
                    out.append(p)
    out.sort(key=lambda d: d["pagerank"], reverse=True)
    return out


def call_chain(conn: sqlite3.Connection, repo_root: Path,
               from_name: str, to_name: str) -> list[dict]:
    """Shortest call path from `from_name` to `to_name` as ordered hops."""
    g = load_graph(conn, repo_root)
    starts = _symbol_ids_by_name(conn, from_name)
    ends = set(_symbol_ids_by_name(conn, to_name))
    for s in starts:
        if not g.has_node(s):
            continue
        for e in ends:
            if not g.has_node(e):
                continue
            try:
                path = nx.shortest_path(g, s, e)
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                continue
            hops = []
            for sid in path:
                p = _symbol_payload(conn, sid)
                if p:
                    hops.append({
                        "symbol": p["qualified_name"],
                        "path": p["path"],
                        "line": p["line_start"],
                    })
            return hops
    return []


def impact_of_change(conn: sqlite3.Connection, repo_root: Path,
                     symbol_name: str, max_depth: int = 3) -> list[dict]:
    """Symbols affected if `symbol_name` changes: reverse-reachable callers up to depth."""
    g = load_graph(conn, repo_root)
    targets = _symbol_ids_by_name(conn, symbol_name)
    rev = g.reverse(copy=False)
    affected: dict[int, int] = {}  # sid -> min depth
    for t in targets:
        if not g.has_node(t):
            continue
        # BFS up to max_depth over reverse edges (callers depend on the target)
        frontier = {t}
        depth = 0
        while frontier and depth < max_depth:
            depth += 1
            nxt: set[int] = set()
            for node in frontier:
                for pred in rev.successors(node):
                    if pred not in affected:
                        affected[pred] = depth
                        nxt.add(pred)
            frontier = nxt
    out = []
    for sid, depth in affected.items():
        p = _symbol_payload(conn, sid)
        if p:
            p["depth"] = depth
            out.append(p)
    out.sort(key=lambda d: (d["depth"], -d["pagerank"]))
    return out


def downstream_calls(conn: sqlite3.Connection, repo_root: Path, symbol_name: str,
                     max_depth: int = 6, max_nodes: int = 60) -> list[dict]:
    """Ordered downstream call tree from a symbol (F4 flow tracing).

    BFS over `calls` edges (which include the F2 DI-fanned edges to concrete impls),
    returning each reached symbol with its depth and the caller it was reached from.
    Bounded by depth + node budget so a hub method can't explode the trace. Results
    are ordered by (depth, pagerank desc) so the strongest path reads top-down.
    """
    g = load_graph(conn, repo_root)
    starts = _symbol_ids_by_name(conn, symbol_name)
    visited: dict[int, tuple[int, int | None]] = {}  # sid -> (depth, from_sid)
    for s in starts:
        if not g.has_node(s) or s in visited:
            continue
        visited[s] = (0, None)
        frontier = [s]
        depth = 0
        while frontier and depth < max_depth and len(visited) < max_nodes:
            depth += 1
            nxt: list[int] = []
            for node in frontier:
                for succ in g.successors(node):
                    if g[node][succ].get("kind") not in ("calls",):
                        continue
                    if succ not in visited:
                        visited[succ] = (depth, node)
                        nxt.append(succ)
                        if len(visited) >= max_nodes:
                            break
                if len(visited) >= max_nodes:
                    break
            frontier = nxt
        break  # only trace from the first matching start (most relevant by pagerank)

    out: list[dict] = []
    for sid, (depth, from_sid) in visited.items():
        p = _symbol_payload(conn, sid)
        if not p:
            continue
        p["depth"] = depth
        p["from_symbol_id"] = from_sid
        out.append(p)
    out.sort(key=lambda d: (d["depth"], -d["pagerank"]))
    return out


def orphans(conn: sqlite3.Connection, repo_root: Path) -> list[dict]:
    """Zero in/out-degree symbols (dead-code report)."""
    g = load_graph(conn, repo_root)
    out = []
    for node in g.nodes():
        if g.in_degree(node) == 0 and g.out_degree(node) == 0:
            p = _symbol_payload(conn, node)
            if p and p["kind"] not in ("file",):
                out.append(p)
    out.sort(key=lambda d: d["path"])
    return out


def dependency_neighbors(conn: sqlite3.Connection, path: str) -> dict:
    """Files imported-by / importing the given file (structural navigation, §11)."""
    row = conn.execute("SELECT id FROM files WHERE path=?", (path,)).fetchone()
    if row is None:
        return {"path": path, "imports": [], "imported_by": []}
    fid = row["id"]
    imports = [
        r["path"] for r in conn.execute(
            "SELECT DISTINCT f.path FROM edges e JOIN files f ON f.id=e.dst_file_id "
            "WHERE e.kind='imports' AND e.src_file_id=? AND e.dst_file_id IS NOT NULL "
            "ORDER BY f.path",
            (fid,),
        )
    ]
    imported_by = [
        r["path"] for r in conn.execute(
            "SELECT DISTINCT f.path FROM edges e JOIN files f ON f.id=e.src_file_id "
            "WHERE e.kind='imports' AND e.dst_file_id=? ORDER BY f.path",
            (fid,),
        )
    ]
    return {"path": path, "imports": imports, "imported_by": imported_by}
