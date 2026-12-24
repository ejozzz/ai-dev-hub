"""Symbol + file tools: find_symbol, find_references (spec §11)."""

from __future__ import annotations

import sqlite3


def find_symbol(conn: sqlite3.Connection, name: str, kind: str | None = None) -> dict:
    sql = (
        "SELECT s.name, s.qualified_name, s.kind, s.signature, s.line_start, s.line_end, f.path "
        "FROM symbols s JOIN files f ON f.id = s.file_id "
        "WHERE (s.name = ? OR s.qualified_name = ?)"
    )
    params: list = [name, name]
    if kind:
        sql += " AND s.kind = ?"
        params.append(kind)
    sql += " ORDER BY s.pagerank_score DESC LIMIT 50"
    matches = [
        {
            "name": r["name"],
            "qualified_name": r["qualified_name"],
            "kind": r["kind"],
            "signature": r["signature"],
            "path": r["path"],
            "line_start": r["line_start"],
            "line_end": r["line_end"],
        }
        for r in conn.execute(sql, params)
    ]
    return {"query": name, "matches": matches, "count": len(matches)}


def find_references(conn: sqlite3.Connection, symbol_name: str) -> dict:
    """Where a symbol is used: incoming calls/references edges with source file:line."""
    rows = conn.execute(
        """
        SELECT DISTINCT sf.path AS src_path, ss.name AS src_symbol,
               ss.line_start AS src_line, e.kind AS kind
        FROM edges e
        JOIN symbols ds ON ds.id = e.dst_symbol_id
        LEFT JOIN symbols ss ON ss.id = e.src_symbol_id
        JOIN files sf ON sf.id = e.src_file_id
        WHERE (ds.name = ? OR ds.qualified_name = ?)
          AND e.kind IN ('calls', 'references')
        ORDER BY sf.path, src_line
        """,
        (symbol_name, symbol_name),
    ).fetchall()
    refs = [
        {
            "path": r["src_path"],
            "symbol": r["src_symbol"],
            "line": r["src_line"],
            "kind": r["kind"],
        }
        for r in rows
    ]
    return {"symbol": symbol_name, "references": refs, "count": len(refs)}
