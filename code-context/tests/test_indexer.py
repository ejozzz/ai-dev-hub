"""Indexer expectations (spec Addendum A.11)."""


def _names(conn):
    return {r["qualified_name"] for r in conn.execute("SELECT qualified_name FROM symbols")}


def test_source_files_indexed(conn):
    paths = {r["path"] for r in conn.execute("SELECT path FROM files WHERE is_deleted=0")}
    assert "auth/session.py" in paths
    assert "web/handlers.js" in paths


def test_readme_indexed_as_doc(conn):
    # Docs are now first-class: a README.md is indexed as a 'doc' file and its headings
    # become 'section' symbols (searchable). This is intentional (UR/CR/SRS support).
    paths = {r["path"] for r in conn.execute("SELECT path FROM files WHERE is_deleted=0")}
    assert "README.md" in paths
    lang = conn.execute("SELECT lang FROM files WHERE path='README.md'").fetchone()[0]
    assert lang == "doc"


def test_expected_symbols_present(conn):
    names = _names(conn)
    for expected in (
        "auth.session.SessionManager",
        "auth.session.SessionManager.refresh",
        "auth.session.login",
        "auth.passwords.hash_password",
        "auth.tokens.Token",
        "cli.registry.register_command",
        "web.handlers.handleLogin",
        "web.util.helper",
    ):
        assert expected in names, expected


def test_unresolved_fetch_edge(conn):
    """The JS `fetch` call is unresolved -> recorded with dst_symbol_id NULL."""
    n = conn.execute(
        "SELECT COUNT(*) FROM edges WHERE kind='references' AND dst_symbol_id IS NULL"
    ).fetchone()[0]
    assert n >= 1


def test_chunks_created(conn):
    n = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    assert n > 0
