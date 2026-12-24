from pathlib import Path

from code_context.tools import discovery


def _mk_git_repo(root: Path, rel_file: str, content: str) -> None:
    (root / ".git").mkdir(parents=True, exist_ok=True)
    f = root / rel_file
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8")


def test_discovers_git_repos(tmp_path):
    ws = tmp_path / "ws"
    _mk_git_repo(ws / "backend", "app.py", "def f(): pass\n")
    _mk_git_repo(ws / "frontend", "src/app.js", "export function g(){}\n")
    cands = discovery.discover_repos(ws)
    roots = {c.root.name for c in cands}
    assert roots == {"backend", "frontend"}
    assert all(c.kind == "git" for c in cands)
    assert all(c.indexable_files >= 1 for c in cands)
    assert all(not c.already_indexed for c in cands)


def test_root_is_git_repo(tmp_path):
    _mk_git_repo(tmp_path, "main.py", "x = 1\n")
    cands = discovery.discover_repos(tmp_path)
    assert len(cands) == 1
    assert cands[0].root == tmp_path.resolve()


def test_source_fallback_when_no_git(tmp_path):
    ws = tmp_path / "ws"
    (ws / "svc").mkdir(parents=True)
    (ws / "svc" / "a.py").write_text("def a(): pass\n")
    cands = discovery.discover_repos(ws)
    assert any(c.root.name == "svc" and c.kind == "source" for c in cands)


def test_ignores_noise_dirs(tmp_path):
    ws = tmp_path / "ws"
    _mk_git_repo(ws / "real", "a.py", "def a(): pass\n")
    (ws / "node_modules" / "pkg").mkdir(parents=True)
    (ws / "node_modules" / "pkg" / "b.js").write_text("x\n")
    cands = discovery.discover_repos(ws)
    assert {c.root.name for c in cands} == {"real"}
