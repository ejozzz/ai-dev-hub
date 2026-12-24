"""Git recording + repo_status stale detection (dev-hub support)."""

import subprocess
import shutil
from pathlib import Path

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync
from code_context.indexing.gitinfo import get_git_info
from code_context.tools.registry import RepoRegistry

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


def _has_git() -> bool:
    try:
        subprocess.run(["git", "--version"], capture_output=True, timeout=5)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


requires_git = pytest.mark.skipif(not _has_git(), reason="git not available")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def test_gitinfo_non_git_is_graceful(tmp_path):
    gi = get_git_info(tmp_path)
    assert gi.is_git is False
    assert gi.branch is None and gi.commit is None


@requires_git
def test_gitinfo_reads_branch_and_commit(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    _git(repo, "init")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    _git(repo, "checkout", "-b", "dev")

    gi = get_git_info(repo)
    assert gi.is_git is True
    assert gi.branch == "dev"
    assert gi.commit and len(gi.commit) >= 7
    assert gi.detached is False


@requires_git
def test_index_records_git_state(tmp_path):
    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    _git(repo, "init")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    _git(repo, "checkout", "-b", "dev")

    sync.full_index(Config(), repo, embed=False)
    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    assert db.get_meta(conn, "indexed_is_git") == "1"
    assert db.get_meta(conn, "indexed_branch") == "dev"
    assert db.get_meta(conn, "indexed_commit")
    conn.close()


@requires_git
def test_repo_status_detects_branch_switch(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    (repo / "a.py").write_text("def alpha():\n    return 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    _git(repo, "checkout", "-b", "dev")
    (repo / "b.py").write_text("def beta():\n    return 2\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "dev")

    sync.full_index(Config(), repo, embed=False)
    reg = RepoRegistry.create(repos=[repo])
    name = reg.names()[0]

    st = reg.resolve(name).status()
    assert st["stale"] is False
    assert st["git"]["indexed_branch"] == "dev"

    # switch branch WITHOUT refreshing -> stale
    _git(repo, "checkout", "master")
    st2 = reg.resolve(name).status()
    assert st2["stale"] is True
    assert st2["git"]["current_branch"] in ("master", "main")

    # refresh -> back in sync, dev-only symbol removed
    sync.incremental_sync(Config(), repo)
    st3 = reg.resolve(name).status()
    assert st3["stale"] is False
    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    n = conn.execute("SELECT COUNT(*) FROM symbols WHERE name='beta'").fetchone()[0]
    conn.close()
    assert n == 0


@requires_git
def test_cross_process_refresh_visible_to_live_conn(tmp_path):
    """A live read connection sees a separate cc_refresh without restart (WAL)."""
    import sys

    repo = tmp_path / "r"
    shutil.copytree(FIXTURE, repo)
    sync.full_index(Config(), repo, embed=False)

    live = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    assert live.execute(
        "SELECT COUNT(*) FROM symbols WHERE name='brand_new'").fetchone()[0] == 0

    (repo / "auth" / "new.py").write_text("def brand_new():\n    return 42\n")
    code = ("from pathlib import Path; from code_context.config import Config;"
            "from code_context.indexing import sync;"
            f"sync.incremental_sync(Config(), Path(r'{repo}'))")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert r.returncode == 0

    # same connection, no restart
    assert live.execute(
        "SELECT COUNT(*) FROM symbols WHERE name='brand_new'").fetchone()[0] == 1
    live.close()


@requires_git
def test_submodule_branch_change_marks_stale(tmp_path):
    """A branch change inside a submodule (root unchanged) must flip stale=true (Option A)."""
    base = tmp_path

    # upstream repo to be used as a submodule
    sub_up = base / "sub_upstream"
    sub_up.mkdir()
    _git(sub_up, "init")
    _git(sub_up, "config", "user.email", "t@t")
    _git(sub_up, "config", "user.name", "t")
    (sub_up / "svc.py").write_text("def service():\n    return 1\n")
    _git(sub_up, "add", "-A")
    _git(sub_up, "commit", "-m", "init")
    _git(sub_up, "branch", "-M", "main")

    # root repo with the submodule at ./backend
    root = base / "root"
    root.mkdir()
    _git(root, "init")
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "protocol.file.allow", "always")
    (root / "top.py").write_text("def top():\n    return 0\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "root")
    _git(root, "-c", "protocol.file.allow=always", "submodule", "add", str(sub_up), "backend")
    _git(root, "commit", "-m", "add sub")

    sync.full_index(Config(), root, embed=False)
    reg = RepoRegistry.create(repos=[root])
    name = reg.names()[0]

    st = reg.resolve(name).status()
    if not st["git"]["submodules"]:
        pytest.skip("submodule not materialized in this git environment")
    assert st["stale"] is False
    assert st.get("stale_submodules") == []

    # switch ONLY the submodule's branch; root stays put
    backend = root / "backend"
    _git(backend, "checkout", "-b", "dev")
    (backend / "n.py").write_text("def n():\n    return 9\n")
    _git(backend, "add", "-A")
    _git(backend, "commit", "-m", "dev")

    st2 = reg.resolve(name).status()
    assert st2["stale"] is True
    assert "backend" in st2.get("stale_submodules", [])
    # root branch itself did not change
    assert st2["git"]["indexed_branch"] == st2["git"]["current_branch"]
