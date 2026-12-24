"""Stdio smoke test for the FROZEN winserver-connector MCP server.

Spawns dist/winserver_connector_server/winserver_connector_server.exe and drives
the MCP stdio handshake (initialize -> notifications/initialized -> tools/list)
using the official MCP client. Asserts that all win_* tools are exposed, then
verifies the in-code confirm gate: a mutating tool called WITHOUT `confirm`
returns a requires_confirmation payload (and makes NO connection).

On ALL assertions passing it writes {"smoke_test_passed": true} to
ai-dev-hub/.agents/tasks/win-freeze-status.json and prints 'SMOKE PASS'.
On any failure it prints the error and exits non-zero WITHOUT writing the file.

Runs WITHOUT a live Windows server: tools/list and the confirm gate need no host.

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

# Ensure winserver_connector (project root package) is importable for the
# in-process confirm-gate check regardless of the working directory.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

EXE_PATH = (
    PROJECT_ROOT
    / "dist"
    / "winserver_connector_server"
    / "winserver_connector_server.exe"
)

# ai-dev-hub/.agents/tasks/win-freeze-status.json (ABSOLUTE, outside this project).
STATUS_FILE = (
    PROJECT_ROOT.parent
    / "ai-dev-hub"
    / ".agents"
    / "tasks"
    / "win-freeze-status.json"
)

EXPECTED_TOOLS = {
    # connection management (read-only)
    "win_save_connection",
    "win_list_connections",
    "win_set_active_connection",
    "win_remove_connection",
    "win_test_connection",
    "win_disconnect",
    # inspection (read-only)
    "win_system_info",
    "win_iis_sites",
    "win_iis_site_status",
    "win_event_log",
    "win_service_status",
    "win_read_log",
    # state-changing (confirm-gated)
    "win_run_powershell",
    "win_restart_service",
    "win_set_service",
    "win_recycle_app_pool",
    "win_set_app_pool",
    "win_restart_iis_site",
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


def _check_confirm_gate() -> None:
    """Assert a mutating tool refuses to act without `confirm` and makes no connection."""
    from winserver_connector.server import win_run_powershell

    # No confirm -> must return the requires_confirmation payload (no network).
    res = win_run_powershell("Get-Process")
    if not isinstance(res, dict):
        raise AssertionError(
            f"win_run_powershell returned non-dict without confirm: {res!r}"
        )
    if res.get("requires_confirmation") is not True:
        raise AssertionError(
            f"win_run_powershell did NOT gate on confirm: {res!r}"
        )
    if res.get("success") is not False:
        raise AssertionError(
            f"win_run_powershell gate payload should have success=False: {res!r}"
        )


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
        _check_confirm_gate()
    except Exception as e:
        print(f"ERROR: confirm-gate assertion failed: {e}", file=sys.stderr)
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
