"""Parser recursion-safety + per-file error isolation (A.6). No file kills the run."""

from pathlib import Path

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import indexer, sync
from code_context.parsers.registry import parser_for_path


def test_deeply_nested_file_does_not_crash():
    """5000-level nested expression would exhaust a recursive walk; iterative is fine."""
    deep = b"x = " + b"f(" * 5000 + b"1" + b")" * 5000 + b"\n"
    pf = parser_for_path("deep.py").parse_file("deep.py", deep)
    assert len(pf.calls) == 5000  # all calls found, no RecursionError


def test_deep_nesting_all_languages():
    cases = {
        "d.py": b"x=" + b"f(" * 3000 + b"1" + b")" * 3000 + b"\n",
        "d.js": b"var x=" + b"f(" * 3000 + b"1" + b")" * 3000 + b";\n",
        "D.java": b"class D{int m(){return " + b"f(" * 3000 + b"1" + b")" * 3000 + b";}}\n",
        "D.cs": b"class D{int M(){return " + b"F(" * 3000 + b"1" + b")" * 3000 + b";}}\n",
    }
    for path, src in cases.items():
        pf = parser_for_path(path).parse_file(path, src)  # must not raise
        assert len(pf.calls) == 3000


def test_bad_file_does_not_abort_run(tmp_path, monkeypatch):
    repo = tmp_path / "r"
    (repo / "src").mkdir(parents=True)
    for i in range(5):
        (repo / "src" / f"Good{i}.py").write_text(f"def g{i}():\n    return {i}\n")
    (repo / "src" / "Boom.py").write_text("def boom():\n    return 0\n")

    orig = indexer.index_file

    def boom(conn, wf, source, embedder=None, *, max_error_ratio=0.3):
        if "Boom" in wf.rel_path:
            raise RuntimeError("simulated failure")
        return orig(conn, wf, source, embedder, max_error_ratio=max_error_ratio)

    monkeypatch.setattr(sync, "index_file", boom)

    res = sync.full_index(Config(), repo, embed=False)
    assert res.indexed == 5          # all good files indexed
    assert res.errors == 1           # the bad one recorded
    assert "src/Boom.py" in res.error_files

    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    paths = {r["path"] for r in conn.execute("SELECT path FROM files WHERE is_deleted=0")}
    conn.close()
    assert paths == {f"src/Good{i}.py" for i in range(5)}


def test_build_dirs_ignored(tmp_path):
    repo = tmp_path / "r"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "A.java").write_text("package p;\npublic class A {}\n")
    for noise in ("target", "build", "out", "bin", "obj", "node_modules"):
        d = repo / noise
        d.mkdir()
        (d / "Gen.java").write_text("package p;\npublic class Gen {}\n")

    sync.full_index(Config(), repo, embed=False)
    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    paths = {r["path"] for r in conn.execute("SELECT path FROM files WHERE is_deleted=0")}
    conn.close()
    assert paths == {"src/A.java"}   # only the real source, all build dirs ignored
