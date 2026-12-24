"""Graph tool wrappers (spec §11). Thin adapters over graph.queries."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ..graph import queries as gq


def callers_of(conn: sqlite3.Connection, repo_root: Path, symbol_name: str) -> dict:
    res = gq.callers_of(conn, repo_root, symbol_name)
    return {"symbol": symbol_name, "callers": res, "count": len(res)}


def callees_of(conn: sqlite3.Connection, repo_root: Path, symbol_name: str) -> dict:
    res = gq.callees_of(conn, repo_root, symbol_name)
    return {"symbol": symbol_name, "callees": res, "count": len(res)}


def call_chain(conn: sqlite3.Connection, repo_root: Path, from_name: str, to_name: str) -> dict:
    hops = gq.call_chain(conn, repo_root, from_name, to_name)
    return {"from": from_name, "to": to_name, "hops": hops, "found": bool(hops)}


def impact_of_change(conn: sqlite3.Connection, repo_root: Path, symbol_name: str) -> dict:
    res = gq.impact_of_change(conn, repo_root, symbol_name)
    return {"symbol": symbol_name, "affected": res, "count": len(res)}


def dependency_neighbors(conn: sqlite3.Connection, path: str) -> dict:
    return gq.dependency_neighbors(conn, path)
