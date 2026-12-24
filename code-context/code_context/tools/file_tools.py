"""File tools: file_outline, read_range (spec §11). read_range caps at 400 lines."""

from __future__ import annotations

import sqlite3
from pathlib import Path

_READ_CAP = 400


def file_outline(conn: sqlite3.Connection, path: str) -> dict:
    rows = conn.execute(
        "SELECT s.name, s.qualified_name, s.kind, s.line_start, s.line_end, s.signature "
        "FROM symbols s JOIN files f ON f.id = s.file_id "
        "WHERE f.path = ? AND f.is_deleted = 0 "
        "ORDER BY s.line_start",
        (path,),
    ).fetchall()
    symbols = [
        {
            "name": r["name"],
            "qualified_name": r["qualified_name"],
            "kind": r["kind"],
            "line_start": r["line_start"],
            "line_end": r["line_end"],
            "signature": r["signature"],
        }
        for r in rows
    ]
    return {"path": path, "symbols": symbols, "count": len(symbols)}


def read_range(repo_root: Path, path: str, start: int, end: int) -> dict:
    """Return exact lines [start, end] (1-indexed inclusive), capped at 400 lines."""
    if end < start:
        start, end = end, start
    if end - start + 1 > _READ_CAP:
        end = start + _READ_CAP - 1

    abs_path = (repo_root / path).resolve()
    # prevent path traversal outside the repo
    try:
        abs_path.relative_to(repo_root.resolve())
    except ValueError:
        return {"path": path, "error": "path is outside the repository"}
    if not abs_path.is_file():
        return {"path": path, "error": "file not found"}

    lines = abs_path.read_text(encoding="utf-8", errors="replace").splitlines()
    lo = max(1, start)
    hi = min(len(lines), end)
    selected = lines[lo - 1:hi]
    return {
        "path": path,
        "start": lo,
        "end": hi,
        "text": "\n".join(selected),
        "truncated": (end - start + 1) > _READ_CAP,
    }
