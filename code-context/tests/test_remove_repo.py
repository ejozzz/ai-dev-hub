"""Repo removal: unregister (keep index) and full delete."""

import asyncio
import shutil
from pathlib import Path

import pytest

from code_context.config import Config
from code_context.db import connection as db
from code_context.indexing import sync
from code_context.tools.registry import RepoNotFoundError, RepoRegistry
from code_context.tools.server import build_server

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


def _data(result):
    return getattr(result, "data", None)


@pytest.fixture()
def two_indexed(tmp_path):
    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    shutil.copytree(FIXTURE, a)
    shutil.copytree(FIXTURE, b)
    sync.full_index(Config(), a)
    sync.full_index(Config(), b)
    return a, b


def test_default_removes_index_and_frees_space(two_indexed):
    a, b = two_indexed
    reg = RepoRegistry.create(repos=[a, b])
    res = reg.remove_repo("alpha")  # default: delete index
    assert res["removed"] == "alpha"
    assert res["index_deleted"] is True
    assert res.get("freed_bytes", 0) > 0
    assert "alpha" not in reg.names()
    # index gone from disk, source intact
    assert not (a / ".code-context").exists()
    assert (a / "auth" / "session.py").is_file()
    with pytest.raises(RepoNotFoundError):
        reg.resolve("alpha")


def test_keep_index_only_unregisters(two_indexed):
    a, b = two_indexed
    reg = RepoRegistry.create(repos=[a, b])
    res = reg.remove_repo("beta", delete_index=False)
    assert res["index_deleted"] is False
    assert "beta" not in reg.names()
    # index kept on disk for a fast re-add
    assert db.db_path_for_repo(b).is_file()


def test_remove_via_server_tool_default_deletes(two_indexed):
    from fastmcp import Client

    a, b = two_indexed
    reg = RepoRegistry.create(repos=[a, b])
    mcp = build_server(reg)

    async def go():
        async with Client(mcp) as c:
            # default deletes the index and reports freed space
            r = _data(await c.call_tool("remove_repo", {"repo": "alpha"}))
            assert r["index_deleted"] is True
            assert "freed" in r
            assert not (a / ".code-context").exists()
            assert "alpha" not in r["remaining"]

            # querying the removed repo now errors
            q = _data(await c.call_tool("find_symbol", {"name": "login", "repo": "alpha"}))
            assert "error" in q

            # keep_index=true only unregisters
            r2 = _data(await c.call_tool(
                "remove_repo", {"repo": "beta", "keep_index": True}))
            assert r2["index_deleted"] is False
            assert (b / ".code-context").exists()

    asyncio.run(go())
