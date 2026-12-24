"""Batched embedding + lexical-first indexing."""

import shutil
from pathlib import Path

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync
from code_context.indexing.embedder import Embedder
from code_context.indexing.indexer import count_pending_embeddings, embed_pending

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


def test_lexical_first_leaves_pending_then_embed(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    cfg = Config()

    # lexical-first: symbols + FTS built, embeddings deferred
    sync.full_index(cfg, repo, embed=False)

    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    nsym = conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0]
    nchunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    pending = count_pending_embeddings(conn)
    embedded = conn.execute("SELECT COUNT(*) FROM chunks WHERE is_embedded=1").fetchone()[0]
    conn.close()

    assert nsym > 0 and nchunks > 0
    assert pending > 0          # embeddings were deferred
    assert embedded == 0        # none embedded yet

    # now run the batched embed pass
    conn = db.connect(db.db_path_for_repo(repo))
    emb = Embedder(cfg.embedder.model)
    n = embed_pending(conn, emb, batch_size=128)
    still_pending = count_pending_embeddings(conn)
    conn.close()

    if emb.available:           # only assert when the model loaded
        assert n == pending
        assert still_pending == 0


def test_full_index_embeds_by_default(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    cfg = Config()
    sync.full_index(cfg, repo)  # embed=True default

    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    pending = count_pending_embeddings(conn)
    conn.close()
    emb = Embedder(cfg.embedder.model)
    if emb.available:
        assert pending == 0     # all pending chunks embedded during the run
