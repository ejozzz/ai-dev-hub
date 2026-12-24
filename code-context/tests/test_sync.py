"""Incremental sync engine (spec §8, Addendum A.8)."""

import shutil
from pathlib import Path

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


def _sym_names(conn):
    return {r["qualified_name"] for r in conn.execute("SELECT qualified_name FROM symbols")}


def test_incremental_add_and_change(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo)
    cfg = Config()
    sync.full_index(cfg, repo)

    # add a new file
    (repo / "auth" / "extra.py").write_text(
        "def brand_new_symbol():\n    return 1\n", encoding="utf-8"
    )
    res = sync.incremental_sync(cfg, repo)
    assert res.indexed == 1

    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    assert "auth.extra.brand_new_symbol" in _sym_names(conn)
    conn.close()

    # change an existing file: add a function to passwords.py
    p = repo / "auth" / "passwords.py"
    p.write_text(p.read_text() + "\n\ndef salted(pw):\n    return pw\n", encoding="utf-8")
    res2 = sync.incremental_sync(cfg, repo)
    assert res2.reindexed == 1

    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    assert "auth.passwords.salted" in _sym_names(conn)
    conn.close()


def test_incremental_delete(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(FIXTURE, repo)
    cfg = Config()
    sync.full_index(cfg, repo)

    (repo / "web" / "handlers.js").unlink()
    res = sync.incremental_sync(cfg, repo)
    assert res.deleted == 1

    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    paths = {r["path"] for r in conn.execute("SELECT path FROM files WHERE is_deleted=0")}
    assert "web/handlers.js" not in paths
    conn.close()
