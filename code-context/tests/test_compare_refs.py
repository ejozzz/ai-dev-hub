"""Local branch-to-branch compare: file-level + symbol-level (compare_refs tool)."""

import asyncio
import subprocess
from pathlib import Path

import pytest

from code_context.indexing.gitcompare import compare_refs
from code_context.indexing.symbol_diff import diff_symbols
from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server


def _has_git() -> bool:
    try:
        subprocess.run(["git", "--version"], capture_output=True, timeout=5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


requires_git = pytest.mark.skipif(not _has_git(), reason="git not available")


def _git(repo, *a):
    subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)


@pytest.fixture()
def two_branch_repo(tmp_path):
    """A repo with 'sit' and 'uat' branches differing by files + symbols."""
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    # base on sit
    (repo / "svc.py").write_text(
        "def alpha():\n    return 1\n\ndef to_remove():\n    return 0\n")
    (repo / "keep.py").write_text("def keep():\n    return 9\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "base")
    _git(repo, "branch", "-m", "sit")
    # uat: add a func, remove one, change a signature, add a new file, delete keep.py
    _git(repo, "checkout", "-b", "uat")
    (repo / "svc.py").write_text(
        "def alpha(x):\n    return x\n\ndef brand_new():\n    return 2\n")
    (repo / "new.py").write_text("def only_on_uat():\n    return 3\n")
    (repo / "keep.py").unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "uat changes")
    _git(repo, "checkout", "sit")
    return repo


@requires_git
def test_file_level_compare(two_branch_repo):
    res = compare_refs(two_branch_repo, "sit", "uat")
    assert res.ok
    by_path = {f.path: f for f in res.files}
    assert by_path["svc.py"].status == "modified"
    assert by_path["new.py"].status == "added"
    assert by_path["keep.py"].status == "deleted"


@requires_git
def test_symbol_level_compare(two_branch_repo):
    res = compare_refs(two_branch_repo, "sit", "uat")
    sym = {s.path: s for s in diff_symbols(two_branch_repo, res)}

    svc = sym["svc.py"]
    added = {c.qualified for c in svc.added}
    removed = {c.qualified for c in svc.removed}
    modified = {c.qualified for c in svc.modified}
    assert "brand_new" in added          # new function
    assert "to_remove" in removed        # deleted function
    assert "alpha" in modified           # signature changed alpha() -> alpha(x)

    # whole-file add/delete reflected as symbol add/remove
    assert "only_on_uat" in {c.qualified for c in sym["new.py"].added}
    assert "keep" in {c.qualified for c in sym["keep.py"].removed}


@requires_git
def test_compare_refs_tool(two_branch_repo):
    from fastmcp import Client

    reg = RepoRegistry.create(repos=[])
    mcp = build_server(reg)

    def data(r):
        return getattr(r, "data", None)

    async def go():
        async with Client(mcp) as c:
            r = data(await c.call_tool("compare_refs", {
                "ref_a": "sit", "ref_b": "uat", "repo": str(two_branch_repo)}))
            assert r["summary"]["files_changed"] == 3
            assert "symbol_changes" in r
            # bogus ref -> clear error
            e = data(await c.call_tool("compare_refs", {
                "ref_a": "nope", "ref_b": "uat", "repo": str(two_branch_repo)}))
            assert "error" in e

    asyncio.run(go())


def test_compare_non_git_dir(tmp_path):
    res = compare_refs(tmp_path, "a", "b")
    assert res.ok is False
    assert "not a git repository" in res.error
