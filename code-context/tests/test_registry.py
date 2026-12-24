import shutil
from pathlib import Path

import pytest

from code_context.config import Config
from code_context.indexing import sync
from code_context.tools.registry import (
    IndexMissingError,
    RepoNotFoundError,
    RepoRegistry,
)

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


@pytest.fixture()
def two_repos(tmp_path):
    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    shutil.copytree(FIXTURE, a)
    shutil.copytree(FIXTURE, b)
    sync.full_index(Config(), a)
    sync.full_index(Config(), b)
    unindexed = tmp_path / "gamma"
    unindexed.mkdir()
    (unindexed / "x.py").write_text("def f(): pass\n")
    return a, b, unindexed


def test_names_and_info(two_repos):
    a, b, u = two_repos
    reg = RepoRegistry.create(repos=[a, b, u])
    names = reg.names()
    assert set(names) == {"alpha", "beta", "gamma"}
    info = {i["name"]: i for i in reg.info()}
    assert info["alpha"]["indexed"] and info["alpha"]["files"] == 10
    assert not info["gamma"]["indexed"]


def test_default_when_multiple_requires_name(two_repos):
    a, b, u = two_repos
    reg = RepoRegistry.create(repos=[a, b, u])
    # more than one indexed -> no implicit default
    assert reg.default_name() is None
    with pytest.raises(RepoNotFoundError):
        reg.resolve(None)


def test_single_repo_default(tmp_path):
    a = tmp_path / "solo"
    shutil.copytree(FIXTURE, a)
    sync.full_index(Config(), a)
    reg = RepoRegistry.create(repos=[a])
    assert reg.default_name() == "solo"
    assert reg.resolve(None).name == "solo"


def test_resolve_by_name_and_path(two_repos):
    a, b, u = two_repos
    reg = RepoRegistry.create(repos=[a, b, u])
    assert reg.resolve("alpha").root == a.resolve()
    assert reg.resolve(str(b)).root == b.resolve()


def test_missing_index_raises(two_repos):
    a, b, u = two_repos
    reg = RepoRegistry.create(repos=[a, b, u])
    handle = reg.resolve("gamma")
    assert not handle.has_index
    with pytest.raises(IndexMissingError):
        _ = handle.conn


def test_conn_usable_across_threads(two_repos):
    """RepoHandle.conn must be usable from worker threads (MCP dispatches on a pool)."""
    import threading

    a, b, u = two_repos
    reg = RepoRegistry.create(repos=[a])
    handle = reg.resolve("alpha")
    results = {}

    def worker():
        c = handle.conn
        results["count"] = c.execute("SELECT COUNT(*) FROM files").fetchone()[0]

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert results["count"] >= 9
    reg.close()
