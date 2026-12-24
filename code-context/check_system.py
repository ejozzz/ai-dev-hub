"""Hands-on system check: drives the code-context MCP server end to end.

Usage:
  .\.venv\Scripts\python.exe check_system.py --repo "D:\\path\\to\\your\\repo"
  .\.venv\Scripts\python.exe check_system.py --workspace "D:\\path\\to\\workspace"

With --repo: indexes one repo (if needed) and runs every query tool against it.
With --workspace: discovers + indexes all repos under it, then queries across them.
If neither is given, it indexes the bundled test fixture so you can see a full run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import tempfile
import time
from pathlib import Path

from fastmcp import Client

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "tests" / "fixtures" / "mini_repo"


def data(r):
    return getattr(r, "data", None)


def show(title: str, payload) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'-' * 70}")
    print(json.dumps(payload, indent=2, default=str)[:2000])


async def run(server_args: list[str], repo_name_hint: str | None,
              workspace: str | None) -> None:
    config = {"mcpServers": {"code-context": {
        "command": str(HERE / ".venv" / "Scripts" / "cc_serve.exe"),
        "args": server_args,
    }}}

    async with Client(config) as c:
        tools = sorted(t.name for t in await c.list_tools())
        print(f"Connected. {len(tools)} tools available:")
        print("  " + ", ".join(tools))

        # If a workspace was given, discover + index everything under it.
        if workspace:
            show("discover_repos", data(await c.call_tool(
                "discover_repos", {"workspace_path": workspace})))
            iw = data(await c.call_tool(
                "index_workspace", {"workspace_path": workspace, "background": True}))
            show("index_workspace", iw)
            # watch progress with the human-readable summary
            print("\nWatching indexing progress (Ctrl+C to stop watching):")
            for _ in range(6000):
                st = data(await c.call_tool("index_status", {}))
                print("  " + st["summary"])
                if st["active"] == 0:
                    break
                time.sleep(3)

        # What repos does the server know about?
        repos = data(await c.call_tool("list_repos", {}))
        show("list_repos", repos)
        names = [r["name"] for r in repos["repos"] if r["indexed"]]
        if not names:
            print("\nNo indexed repos yet. Nothing more to query.")
            return
        repo = repo_name_hint if repo_name_hint in names else names[0]
        print(f"\nQuerying repo: {repo}")

        show("repo_map (structure overview)", data(await c.call_tool(
            "repo_map", {"repo": repo, "budget_tokens": 400})))

        # pick a symbol from the repo map to demo the graph tools
        show("search_code (semantic/lexical)", data(await c.call_tool(
            "search_code", {"query": "authentication or login", "repo": repo, "top_k": 5})))

        if len(names) > 1:
            show("search_all (across ALL repos)", data(await c.call_tool(
                "search_all", {"query": "login", "top_k": 6})))

        print("\nTip: use find_symbol / callers_of / call_chain / read_range with a real")
        print("     symbol name from the repo_map or search_code output above.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=None, help="Index+query a single repo path.")
    ap.add_argument("--workspace", default=None, help="Discover+index all repos under a dir.")
    args = ap.parse_args()

    server_args: list[str] = []
    repo_hint = None

    if args.repo:
        # index it up front via the CLI path so the server sees it immediately
        from code_context.config import load_config
        from code_context.indexing import sync
        repo = Path(args.repo).resolve()
        from code_context.db import connection as db
        if not db.db_path_for_repo(repo).is_file():
            print(f"Indexing {repo} (first time)...")
            sync.full_index(load_config(), repo)
        server_args = ["--repo", str(repo)]
        repo_hint = repo.name
    elif args.workspace:
        server_args = ["--repo", str(Path(args.workspace).resolve())]
    else:
        # demo mode: index the bundled fixture into a temp repo
        tmp = Path(tempfile.mkdtemp()) / "mini_repo"
        shutil.copytree(FIXTURE, tmp)
        from code_context.config import load_config
        from code_context.indexing import sync
        print(f"Demo mode: indexing bundled fixture at {tmp}")
        sync.full_index(load_config(), tmp)
        server_args = ["--repo", str(tmp)]
        repo_hint = "mini_repo"

    asyncio.run(run(server_args, repo_hint, args.workspace))


if __name__ == "__main__":
    main()
