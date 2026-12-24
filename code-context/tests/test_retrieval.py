from code_context.config import Config
from code_context.indexing.embedder import Embedder
from code_context.retrieval import bm25, router
from code_context.retrieval.search import search_code


def test_router_precedence(conn):
    assert router.route(conn, "SessionManager") == router.SYMBOLS
    assert router.route(conn, "auth.session.login") == router.SYMBOLS
    assert router.route(conn, "who calls hash_password") == router.GRAPH
    assert router.route(conn, "how does login work") == router.HYBRID_GRAPH
    # not a known symbol, no dot -> hybrid
    assert router.route(conn, "authentication") == router.HYBRID


def test_bm25_lexical_finds_hash_password(conn):
    hits = bm25.search(conn, "hash password", k=10)
    assert hits  # at least one chunk
    chunk_ids = [c for c, _ in hits]
    rows = conn.execute(
        "SELECT DISTINCT s.name FROM chunks c JOIN symbols s ON s.id=c.symbol_id "
        f"WHERE c.id IN ({','.join('?'*len(chunk_ids))})",
        chunk_ids,
    ).fetchall()
    assert any(r["name"] == "hash_password" for r in rows)


def test_search_code_top_result(conn):
    cfg = Config()
    emb = Embedder(cfg.embedder.model)  # may be lexical-only in CI
    results = search_code(conn, emb, "hash a password", cfg=cfg)
    assert results
    assert results[0]["symbol"] == "auth.passwords.hash_password"
