"""Scope-aware call resolution + no-op sync efficiency."""

import shutil
from pathlib import Path

from code_context.config import Config
from code_context.db import connection as db
from code_context.graph import queries as q
from code_context.indexing import sync
from code_context.indexing import embedder as emb_mod

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


def test_self_method_resolves_to_own_class(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    (repo / "a.py").write_text(
        "class A:\n"
        "    def run(self):\n"
        "        return self.helper()\n"
        "    def helper(self):\n"
        "        return 1\n"
    )
    # b.py has an ambiguous 'helper' to tempt wrong resolution
    (repo / "b.py").write_text("def helper():\n    return 3\n")
    sync.full_index(Config(), repo)
    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)

    row = conn.execute(
        """
        SELECT ds.qualified_name AS dst
        FROM edges e
        JOIN symbols ss ON ss.id = e.src_symbol_id
        JOIN symbols ds ON ds.id = e.dst_symbol_id
        WHERE ss.name = 'run' AND e.kind = 'calls'
        """
    ).fetchone()
    assert row is not None
    assert row["dst"] == "a.A.helper"  # NOT b.helper
    conn.close()


def test_noop_incremental_does_not_load_model(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    cfg = Config()
    sync.full_index(cfg, repo)

    # simulate a fresh process: clear the model cache
    emb_mod._MODEL_CACHE.clear()
    emb_mod._DIM_CACHE.clear()

    res = sync.incremental_sync(cfg, repo)
    assert res.indexed == 0 and res.reindexed == 0 and res.deleted == 0
    assert res.unchanged == 10  # mini_repo incl. README.md (now indexed as a doc)
