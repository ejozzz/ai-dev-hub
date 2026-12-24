"""Cross-repo search: fan out across indexed repos, merge + tag results."""

import asyncio
from pathlib import Path

import pytest

from code_context.config import Config
from code_context.indexing import sync
from code_context.tools.registry import RepoRegistry
from code_context.tools.server import build_server


def _data(result):
    return getattr(result, "data", None)


@pytest.fixture()
def backend_frontend(tmp_path):
    be = tmp_path / "backend"
    (be / "api").mkdir(parents=True)
    (be / "api" / "auth.py").write_text(
        "def login_endpoint(request):\n"
        '    """Handle POST /api/login and issue a session token."""\n'
        "    return make_token(request)\n\n"
        "def make_token(user):\n"
        "    return 'tok'\n"
    )
    fe = tmp_path / "frontend"
    (fe / "src").mkdir(parents=True)
    (fe / "src" / "api.js").write_text(
        "export async function loginUser(u, p) {\n"
        "  return fetch('/api/login', {method: 'POST'});\n"
        "}\n"
    )
    cfg = Config()
    sync.full_index(cfg, be)
    sync.full_index(cfg, fe)
    return be, fe


def test_search_all_spans_both_repos(backend_frontend):
    be, fe = backend_frontend
    reg = RepoRegistry.create(repos=[be, fe])
    res = reg.search_all("user login", top_k=10)
    assert set(res["repos_searched"]) == {"backend", "frontend"}
    repos_in_results = {r["repo"] for r in res["results"]}
    # results should include symbols from both repos
    assert "backend" in repos_in_results
    assert "frontend" in repos_in_results
    # every result is tagged and scored
    for r in res["results"]:
        assert "repo" in r and "symbol" in r and "score" in r


def test_search_all_skips_unindexed(tmp_path, backend_frontend):
    be, fe = backend_frontend
    unindexed = tmp_path / "docs"
    unindexed.mkdir()
    (unindexed / "x.py").write_text("def z(): pass\n")
    reg = RepoRegistry.create(repos=[be, fe, unindexed])
    res = reg.search_all("login", top_k=10)
    # the unindexed repo is silently skipped, not an error
    assert "docs" not in res["repos_searched"]
    assert set(res["repos_searched"]) == {"backend", "frontend"}


def test_search_code_star_via_server(backend_frontend):
    from fastmcp import Client

    be, fe = backend_frontend
    reg = RepoRegistry.create(repos=[be, fe])
    mcp = build_server(reg)

    async def go():
        async with Client(mcp) as c:
            r = _data(await c.call_tool(
                "search_code", {"query": "login", "repo": "*", "top_k": 8}))
            assert "repos_searched" in r
            assert set(r["repos_searched"]) == {"backend", "frontend"}

            r2 = _data(await c.call_tool("search_all", {"query": "login"}))
            assert "repos_searched" in r2

    asyncio.run(go())
