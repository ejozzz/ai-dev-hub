"""Stdio smoke test for the FROZEN db-connector MCP server.

Spawns dist/db_connector_server/db_connector_server.exe and drives the MCP
stdio handshake (initialize -> notifications/initialized -> tools/list) using
the official MCP client. Asserts that all nine db_* tools are exposed, then
verifies the in-code query guard rejects a write and accepts a select.

On ALL assertions passing it writes {"smoke_test_passed": true} to
ai-dev-hub/.agents/tasks/db-freeze-status.json and prints 'SMOKE PASS'.
On any failure it prints the error and exits non-zero WITHOUT writing the file.

Runs WITHOUT a live Oracle DB: tools/list and the query guard need no database.

Usage:  .venv\\Scripts\\python.exe scripts\\smoke_stdio.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Ensure db_connector (project root package) is importable for the in-process
# query-guard check regardless of the working directory this script is run from.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

EXE_PATH = PROJECT_ROOT / "dist" / "db_connector_server" / "db_connector_server.exe"

# ai-dev-hub/.agents/tasks/db-freeze-status.json (ABSOLUTE, outside db-connector).
STATUS_FILE = (
    PROJECT_ROOT.parent
    / "ai-dev-hub"
    / ".agents"
    / "tasks"
    / "db-freeze-status.json"
)

EXPECTED_TOOLS = {
    "db_save_connection",
    "db_list_connections",
    "db_set_active_connection",
    "db_remove_connection",
    "db_test_connection",
    "db_run_query",
    "db_list_tables",
    "db_describe_table",
    "db_list_schemas",
}


async def _list_frozen_tools() -> set:
    """Handshake with the frozen exe over stdio and return the tool-name set."""
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"

    params = StdioServerParameters(
        command=str(EXE_PATH),
        args=[],
        env=env,
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()  # initialize + notifications/initialized
            result = await session.list_tools()
            return {tool.name for tool in result.tools}


def _check_query_guard() -> None:
    """Assert the in-code guard accepts a select and rejects a write."""
    from db_connector.query_guard import assert_read_only, QueryGuardError

    # select must pass (returns None, raises nothing)
    assert_read_only("SELECT 1 FROM dual")

    # write must be rejected
    try:
        assert_read_only("DROP TABLE x")
    except QueryGuardError:
        pass
    else:
        raise AssertionError("query guard did NOT reject 'DROP TABLE x'")


def main() -> int:
    if not EXE_PATH.is_file():
        print(f"ERROR: frozen exe not found at {EXE_PATH}", file=sys.stderr)
        return 1

    try:
        tools = asyncio.run(_list_frozen_tools())
    except Exception as e:  # pragma: no cover - surfaced to caller
        print(f"ERROR: stdio handshake failed: {e}", file=sys.stderr)
        return 1

    missing = EXPECTED_TOOLS - tools
    if missing:
        print(
            f"ERROR: frozen server missing expected tools: {sorted(missing)}; "
            f"got {sorted(tools)}",
            file=sys.stderr,
        )
        return 1

    try:
        _check_query_guard()
    except Exception as e:
        print(f"ERROR: query guard assertion failed: {e}", file=sys.stderr)
        return 1

    # All assertions passed -> write the status file ONLY now.
    STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATUS_FILE.write_text(
        json.dumps({"smoke_test_passed": True}), encoding="utf-8"
    )
    print("SMOKE PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
