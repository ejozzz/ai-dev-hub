"""Graph query expectations (spec Addendum A.11)."""

from code_context.graph import queries as q


def test_callers_of_hash_password(conn, indexed_repo):
    callers = {c["qualified_name"] for c in q.callers_of(conn, indexed_repo, "hash_password")}
    assert "auth.session.login" in callers


def test_call_chain_main_to_hash_password(conn, indexed_repo):
    hops = [h["symbol"] for h in q.call_chain(conn, indexed_repo, "main", "hash_password")]
    assert hops == ["cli.main.main", "auth.session.login", "auth.passwords.hash_password"]


def test_callees_of_login(conn, indexed_repo):
    callees = {c["qualified_name"] for c in q.callees_of(conn, indexed_repo, "login")}
    assert "auth.passwords.hash_password" in callees


def test_impact_of_change(conn, indexed_repo):
    affected = {c["qualified_name"] for c in q.impact_of_change(conn, indexed_repo, "hash_password")}
    assert "auth.session.login" in affected
    assert "cli.main.main" in affected  # depth 2


def test_dependency_neighbors(conn):
    dn = q.dependency_neighbors(conn, "auth/session.py")
    assert "auth/passwords.py" in dn["imports"]
    assert "cli/main.py" in dn["imported_by"]


def test_python_relative_import_resolution(conn):
    """`from auth.tokens import Token` style + submodule imports resolve to files."""
    dn = q.dependency_neighbors(conn, "cli/main.py")
    # cli/main.py: `from cli.registry import register_command` and `from auth.session import login`
    assert "cli/registry.py" in dn["imports"]
    assert "auth/session.py" in dn["imports"]
