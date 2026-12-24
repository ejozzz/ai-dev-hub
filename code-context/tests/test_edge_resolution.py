"""Unit tests for import-path resolution (Python relative dots + JS relative)."""

import sqlite3

import pytest

from code_context.db import connection as db
from code_context.indexing.edge_extractor import SymbolIndex


@pytest.fixture()
def idx(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    # register a small set of files mimicking a package layout
    paths = [
        "pkg/__init__.py",
        "pkg/config.py",
        "pkg/db/__init__.py",
        "pkg/db/connection.py",
        "pkg/indexing/sync.py",
        "web/util.js",
        "web/handlers.js",
    ]
    for p in paths:
        conn.execute(
            "INSERT INTO files(path, lang, content_hash, last_indexed) VALUES(?,?,?,0)",
            (p, "python", "h"),
        )
    conn.commit()
    return SymbolIndex(conn), conn


def _path(index, conn, module, from_file):
    fid = index.resolve_import_path(module, from_file)
    if fid is None:
        return None
    return conn.execute("SELECT path FROM files WHERE id=?", (fid,)).fetchone()[0]


def test_relative_one_dot_sibling(idx):
    index, conn = idx
    assert _path(index, conn, ".config", "pkg/indexing/sync.py") is None  # config not in indexing/
    assert _path(index, conn, ".sync", "pkg/indexing/sync.py") == "pkg/indexing/sync.py"


def test_relative_two_dots_parent(idx):
    index, conn = idx
    assert _path(index, conn, "..config", "pkg/indexing/sync.py") == "pkg/config.py"


def test_relative_two_dots_subpackage(idx):
    index, conn = idx
    # `from ..db import connection` resolves the package to __init__.py
    assert _path(index, conn, "..db", "pkg/indexing/sync.py") == "pkg/db/__init__.py"


def test_absolute_dotted(idx):
    index, conn = idx
    assert _path(index, conn, "pkg.config", "pkg/indexing/sync.py") == "pkg/config.py"


def test_js_relative(idx):
    index, conn = idx
    assert _path(index, conn, "./util.js", "web/handlers.js") == "web/util.js"
    assert _path(index, conn, "./util", "web/handlers.js") == "web/util.js"


def test_stdlib_unresolved(idx):
    index, conn = idx
    assert _path(index, conn, "os", "pkg/config.py") is None
