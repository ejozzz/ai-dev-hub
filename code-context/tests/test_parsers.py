from code_context.parsers.registry import lang_for_path, parser_for_path


def test_lang_detection():
    assert lang_for_path("a.py") == "python"
    assert lang_for_path("a.js") == "javascript"
    assert lang_for_path("a.tsx") == "typescript"
    assert lang_for_path("a.md") == "doc"
    assert lang_for_path("a.txt") == "doc"
    assert lang_for_path("a.png") is None


def test_python_symbols_and_calls():
    src = (
        b"from auth.tokens import Token\n\n"
        b"class SessionManager:\n"
        b"    def refresh(self, t):\n"
        b"        return Token(t)\n\n"
        b"def login(u):\n"
        b"    return hash_password(u)\n"
    )
    pf = parser_for_path("s.py").parse_file("s.py", src)
    names = {s.name for s in pf.symbols}
    assert {"SessionManager", "refresh", "login"} <= names
    method = next(s for s in pf.symbols if s.name == "refresh")
    assert method.kind == "method"
    assert method.parent == "SessionManager"
    callees = {c.callee_text for c in pf.calls}
    assert "Token" in callees and "hash_password" in callees
    imp = pf.imports[0]
    assert imp.module == "auth.tokens" and imp.names == ["Token"]


def test_javascript_symbols_and_imports():
    src = (
        b'import { helper } from "./util.js";\n'
        b"export function handleLogin(r) { return helper(r); }\n"
        b"const doThing = (a) => helper(a);\n"
    )
    pf = parser_for_path("h.js").parse_file("h.js", src)
    names = {s.name for s in pf.symbols}
    assert {"handleLogin", "doThing"} <= names
    assert pf.imports[0].module == "./util.js"
    assert "helper" in {c.callee_text for c in pf.calls}
