"""Exercise the MCP server tools in-process through a fastmcp Client."""

import asyncio
import shutil
from pathlib import Path

import pytest

from code_context.config import Config
from code_context.indexing import sync
from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server

FIXTURE = Path(__file__).parent / "fixtures" / "mini_repo"


def _data(result):
    return getattr(result, "data", None)


@pytest.fixture()
def client_two_repos(tmp_path):
    from fastmcp import Client

    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    shutil.copytree(FIXTURE, a)
    shutil.copytree(FIXTURE, b)
    sync.full_index(Config(), a)
    sync.full_index(Config(), b)
    unindexed = tmp_path / "gamma"
    unindexed.mkdir()
    (unindexed / "x.py").write_text("def f(): pass\n")

    reg = RepoRegistry.create(repos=[a, b, unindexed])
    mcp = build_server(reg)
    return Client(mcp)


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)


def test_list_repos_and_routing(client_two_repos):
    async def go():
        async with client_two_repos as c:
            tools = sorted(t.name for t in await c.list_tools())
            assert "list_repos" in tools and "search_code" in tools

            repos = _data(await c.call_tool("list_repos", {}))
            assert {r["name"] for r in repos["repos"]} == {"alpha", "beta", "gamma"}

            # ambiguous -> error asking for repo
            amb = _data(await c.call_tool("find_symbol", {"name": "login"}))
            assert "error" in amb

            # explicit repo routes
            ok = _data(await c.call_tool("find_symbol", {"name": "login", "repo": "alpha"}))
            assert ok["matches"] and ok["repo"] == "alpha"

    _run(go())


def test_path_resolution_and_missing_index(client_two_repos):
    async def go():
        async with client_two_repos as c:
            # basename resolves
            out = _data(await c.call_tool(
                "file_outline", {"path": "session.py", "repo": "alpha"}))
            assert out["path"] == "auth/session.py"

            # missing index -> actionable error
            miss = _data(await c.call_tool("repo_map", {"repo": "gamma"}))
            assert "error" in miss and "cc_index" in miss["error"]

            # unknown file -> helpful error
            nf = _data(await c.call_tool(
                "read_range", {"path": "nope.py", "start": 1, "end": 2, "repo": "alpha"}))
            assert "error" in nf

    _run(go())
