from code_context.tools import pathutil


def test_exact_match(conn):
    res = pathutil.resolve_path(conn, "auth/session.py")
    assert res.ok and res.exact == "auth/session.py"


def test_suffix_match(conn):
    res = pathutil.resolve_path(conn, "session.py")
    assert res.ok and res.exact == "auth/session.py"


def test_basename_match(conn):
    res = pathutil.resolve_path(conn, "handlers.js")
    assert res.ok and res.exact == "web/handlers.js"


def test_no_match(conn):
    res = pathutil.resolve_path(conn, "does_not_exist.py")
    assert not res.ok and res.candidates == []
    err = pathutil.resolution_error("does_not_exist.py", res)
    assert "no indexed file matches" in err["error"]


def test_ambiguous_basename(conn):
    # multiple __init__.py exist (auth/, cli/); basename query is ambiguous
    res = pathutil.resolve_path(conn, "__init__.py")
    assert not res.ok
    assert len(res.candidates) >= 2
    err = pathutil.resolution_error("__init__.py", res)
    assert "ambiguous" in err["error"]
    assert err["candidates"]
