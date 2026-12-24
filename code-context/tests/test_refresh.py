"""refresh_repo / refresh_all pick up latest code (new, changed, deleted files)."""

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
def two_indexed(tmp_path):
    a = tmp_path / "backend"
    b = tmp_path / "frontend"
    shutil.copytree(FIXTURE, a)
    shutil.copytree(FIXTURE, b)
    sync.full_index(Config(), a)
    sync.full_index(Config(), b)
    return a, b


def test_refresh_picks_up_new_changed_deleted(two_indexed):
    from fastmcp import Client

    a, b = two_indexed
    reg = RepoRegistry.create(repos=[a, b])
    mcp = build_server(reg)

    # simulate a code update in backend
    (a / "auth" / "mfa.py").write_text(
        "def brand_new_feature(u):\n    return verify_code(u)\n\n"
        "def verify_code(u):\n    return True\n"
    )
    pw = a / "auth" / "passwords.py"
    pw.write_text(pw.read_text() + "\n\ndef needs_rehash(h):\n    return False\n")
    (a / "web" / "handlers.js").unlink()

    async def go():
        async with Client(mcp) as c:
            r = _data(await c.call_tool("refresh_repo", {"repo": "backend"}))
            res = r["result"]
            assert res["indexed"] == 1     # mfa.py
            assert res["reindexed"] == 1   # passwords.py
            assert res["deleted"] == 1     # handlers.js

            # new + changed symbols queryable, deleted gone
            assert _data(await c.call_tool(
                "find_symbol", {"name": "brand_new_feature", "repo": "backend"}))["count"] > 0
            assert _data(await c.call_tool(
                "find_symbol", {"name": "needs_rehash", "repo": "backend"}))["count"] > 0
            assert _data(await c.call_tool(
                "find_symbol", {"name": "handleLogin", "repo": "backend"}))["count"] == 0

            # edges reflect the new code
            ce = _data(await c.call_tool(
                "callees_of", {"symbol_name": "brand_new_feature", "repo": "backend"}))
            assert any(x["qualified_name"] == "auth.mfa.verify_code" for x in ce["callees"])

    asyncio.run(go())


def test_refresh_all_syncs_every_repo(two_indexed):
    from fastmcp import Client

    a, b = two_indexed
    reg = RepoRegistry.create(repos=[a, b])
    mcp = build_server(reg)

    async def go():
        async with Client(mcp) as c:
            r = _data(await c.call_tool("refresh_all", {}))
            assert r["refreshed"] == 2
            names = {j["repo"] for j in r["jobs"]}
            assert names == {"backend", "frontend"}
            # nothing changed -> all unchanged
            for j in r["jobs"]:
                assert j["result"]["unchanged"] == 10

    asyncio.run(go())
