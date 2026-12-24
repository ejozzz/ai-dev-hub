"""Schema-drift self-healing: an old DB missing newer columns must auto-migrate.

Regression for the 'no such column: should_embed' bug — a pre-004 index DB opened by
newer code must upgrade cleanly instead of erroring.
"""

import sqlite3
from pathlib import Path

from code_context.db import connection as db


def _make_pre004_db(path: Path) -> None:
    conn = sqlite3.connect(str(path), isolation_level=None)
    conn.executescript(
        """
        CREATE TABLE files(id INTEGER PRIMARY KEY, path TEXT, lang TEXT,
            content_hash TEXT, last_indexed REAL, is_deleted INTEGER DEFAULT 0);
        CREATE TABLE symbols(id INTEGER PRIMARY KEY, file_id INTEGER, name TEXT,
            qualified_name TEXT, kind TEXT, line_start INTEGER, line_end INTEGER,
            content_hash TEXT, pagerank_score REAL DEFAULT 0);
        CREATE TABLE chunks(id INTEGER PRIMARY KEY, symbol_id INTEGER, file_id INTEGER,
            chunk_index INTEGER, text TEXT, token_count INTEGER,
            is_embedded INTEGER DEFAULT 0);
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
        INSERT INTO meta VALUES('schema_version','3');
        """
    )
    conn.close()


def test_pre004_db_auto_migrates(tmp_path):
    p = tmp_path / "old.db"
    _make_pre004_db(p)
    cols_before = [r[1] for r in sqlite3.connect(str(p)).execute("PRAGMA table_info(chunks)")]
    assert "should_embed" not in cols_before

    conn = db.connect(p)  # newer code opens it -> must migrate, not raise
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(chunks)")]
        assert "should_embed" in cols
        # must upgrade to the latest schema version (not a hardcoded number, so new
        # migrations don't break this regression test). At minimum past 004.
        latest = max(v for v, _ in db._discover_migrations())  # noqa: SLF001
        assert db.get_meta(conn, "schema_version") == str(latest)
        assert latest >= 4
        # the query that used to crash now works
        n = conn.execute(
            "SELECT COUNT(*) FROM chunks WHERE should_embed=1 AND is_embedded=0"
        ).fetchone()[0]
        assert n == 0
    finally:
        conn.close()


def test_fresh_db_has_should_embed(tmp_path):
    conn = db.connect(tmp_path / "fresh.db")
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(chunks)")]
        assert "should_embed" in cols
    finally:
        conn.close()
