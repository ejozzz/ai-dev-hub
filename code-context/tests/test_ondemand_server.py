"""End-to-end: discover + index a workspace via MCP tools, then query — no restart."""

import asyncio
import time
from pathlib import Path

from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server


def _data(result):
    return getattr(result, "data", None)


def _mk_repo(root: Path, rel: str, content: str) -> None:
    (root / ".git").mkdir(parents=True, exist_ok=True)
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8")


def test_index_workspace_then_query(tmp_path):
    from fastmcp import Client

    ws = tmp_path / "workspace"
    _mk_repo(ws / "backend", "api/auth.py",
             "def login_endpoint(r):\n    return make_token(r)\n\ndef make_token(u):\n    return 't'\n")
    _mk_repo(ws / "frontend", "src/api.js",
             "export async function loginUser(u,p){ return fetch('/api/login'); }\n")

    reg = RepoRegistry.create(repos=[ws])
    mcp = build_server(reg)

    async def go():
        async with Client(mcp) as c:
            disc = _data(await c.call_tool("discover_repos", {"workspace_path": str(ws)}))
            assert disc["count"] == 2

            iw = _data(await c.call_tool(
                "index_workspace", {"workspace_path": str(ws), "background": True}))
            assert iw["started"] == 2

            # poll to completion
            for _ in range(120):
                st = _data(await c.call_tool("index_status", {}))
                if st["active"] == 0 and st["jobs"]:
                    break
                await asyncio.sleep(0.3)
            assert all(j["status"] == "done" for j in st["jobs"])

            # both repos are now live without restart
            lr = _data(await c.call_tool("list_repos", {}))
            indexed = {r["name"] for r in lr["repos"] if r["indexed"]}
            assert "backend" in indexed and "frontend" in indexed

            # cross-repo query works immediately
            sa = _data(await c.call_tool("search_all", {"query": "login"}))
            assert set(sa["repos_searched"]) == {"backend", "frontend"}

    asyncio.run(go())


def test_index_repo_blocking(tmp_path):
    from fastmcp import Client

    repo = tmp_path / "solo"
    _mk_repo(repo, "m.py", "def compute(x):\n    return x + 1\n")
    reg = RepoRegistry.create(repos=[tmp_path])
    mcp = build_server(reg)

    async def go():
        async with Client(mcp) as c:
            # explicit blocking index of a not-yet-indexed repo -> runs to completion
            r = _data(await c.call_tool(
                "index_repo", {"path": str(repo), "background": False}))
            assert r["status"] == "done"
            fs = _data(await c.call_tool("find_symbol", {"name": "compute", "repo": "solo"}))
            assert fs["matches"]

    asyncio.run(go())


def test_index_repo_reattaches_existing_instantly(tmp_path):
    """A second index_repo on an already-indexed repo re-attaches, does not rebuild."""
    from fastmcp import Client

    from code_context.config import Config
    from code_context.indexing import sync

    repo = tmp_path / "solo"
    _mk_repo(repo, "m.py", "def compute(x):\n    return x + 1\n")
    sync.full_index(Config(), repo, embed=False)  # pre-existing index

    reg = RepoRegistry.create(repos=[tmp_path])
    mcp = build_server(reg)

    async def go():
        async with Client(mcp) as c:
            r = _data(await c.call_tool("index_repo", {"path": str(repo)}))
            assert r.get("attached") is True
            assert r.get("rebuilt") is False
            fs = _data(await c.call_tool("find_symbol", {"name": "compute", "repo": "solo"}))
            assert fs["matches"]

    asyncio.run(go())
