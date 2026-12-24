"""Java + C# parsing and indexing (the languages that were previously skipped)."""

import shutil
from pathlib import Path

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync
from code_context.parsers.registry import lang_for_path, parser_for_path


def test_language_detection():
    assert lang_for_path("Foo.java") == "java"
    assert lang_for_path("Bar.cs") == "csharp"


def test_java_parser_symbols_and_calls():
    src = (
        b"package com.example;\n"
        b"import com.example.Token;\n"
        b"public class SessionManager {\n"
        b"  public Token refresh(String t) { return new Token(t); }\n"
        b"  private boolean validate(Token t) { return true; }\n"
        b"}\n"
    )
    pf = parser_for_path("SessionManager.java").parse_file("com/example/SessionManager.java", src)
    names = {s.name for s in pf.symbols}
    assert {"SessionManager", "refresh", "validate"} <= names
    m = next(s for s in pf.symbols if s.name == "refresh")
    assert m.kind == "method" and m.parent == "SessionManager"
    assert any(i.names == ["Token"] for i in pf.imports)
    assert "Token" in {c.callee_text for c in pf.calls}  # new Token(...)


def test_csharp_parser_symbols():
    src = (
        b"using App.Auth;\n"
        b"namespace App {\n"
        b"  public class SessionManager {\n"
        b"    public Token Refresh(string t) { return Validate(t); }\n"
        b"    private bool Validate(Token t) { return true; }\n"
        b"  }\n}\n"
    )
    pf = parser_for_path("SessionManager.cs").parse_file("App/SessionManager.cs", src)
    names = {s.name for s in pf.symbols}
    assert {"SessionManager", "Refresh", "Validate"} <= names
    assert "Validate" in {c.callee_text for c in pf.calls}


def test_java_repo_indexes(tmp_path):
    repo = tmp_path / "javasvc"
    (repo / "com" / "app").mkdir(parents=True)
    (repo / "com" / "app" / "Auth.java").write_text(
        "package com.app;\n"
        "public class Auth {\n"
        "  public String login(String u) { return hash(u); }\n"
        "  private String hash(String u) { return u; }\n"
        "}\n"
    )
    sync.full_index(Config(), repo)
    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    names = {r["qualified_name"] for r in conn.execute("SELECT qualified_name FROM symbols")}
    assert any(n.endswith("Auth") for n in names)
    assert any(n.endswith("Auth.login") for n in names)
    conn.close()
