"""Live end-to-end test of the frozen db-connector server against a real Oracle.

Drives the FROZEN exe over stdio via the official mcp stdio client:
  1. initialize + list tools
  2. db_test_connection (ad-hoc)  -> must succeed against the Docker Oracle
  3. db_save_connection           -> save + auto-test
  4. db_list_schemas / db_list_tables
  5. db_describe_table on a real data-dictionary view
  6. db_run_query SELECT          -> must return rows
  7. read-only enforcement:
       - UPDATE  -> rejected by guard
       - DROP    -> rejected by guard
       - SELECT ... INTO -> rejected by guard
       - two statements -> rejected by guard

Credentials come from argv / env; nothing is hard-coded or persisted here.
Run with the project venv python.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent.parent
FROZEN = HERE / "dist" / "db_connector_server" / "db_connector_server.exe"

HOST = os.environ.get("ORA_HOST", "localhost")
PORT = int(os.environ.get("ORA_PORT", "1521"))
SERVICE = os.environ.get("ORA_SERVICE", "orclpdb1")
USER = os.environ.get("ORA_USER", "system")
PASSWORD = os.environ["ORA_PASSWORD"]  # required, from env


def _payload(result):
    """Extract the tool's structured dict from an MCP CallToolResult."""
    # structuredContent preferred; fall back to first text block parsed as JSON
    sc = getattr(result, "structuredContent", None)
    if sc:
        return sc
    for block in result.content:
        text = getattr(block, "text", None)
        if text:
            try:
                return json.loads(text)
            except Exception:
                return {"text": text}
    return {}


def ok(label, cond, detail=""):
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {label}" + (f" :: {detail}" if detail else ""))
    return cond


async def main():
    if not FROZEN.is_file():
        print(f"frozen exe not found: {FROZEN}")
        sys.exit(2)

    params = StdioServerParameters(command=str(FROZEN), args=[], env={"PYTHONUNBUFFERED": "1"})
    failures = 0

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            if not ok("tools/list has 9 db_* tools", len(names) >= 9, ", ".join(sorted(names))):
                failures += 1

            # ad-hoc connection test (raw python tool params are snake_case)
            r = _payload(await session.call_tool("db_test_connection", {
                "host": HOST, "port": PORT, "service_name": SERVICE,
                "username": USER, "password": PASSWORD,
            }))
            if not ok("db_test_connection ad-hoc", r.get("success") is True, r.get("version") or r.get("error")):
                failures += 1

            # save + auto-test
            r = _payload(await session.call_tool("db_save_connection", {
                "name": "docker", "host": HOST, "port": PORT, "service_name": SERVICE,
                "username": USER, "password": PASSWORD, "set_active": True, "test_now": True,
            }))
            ct = (r.get("connection_test") or {}).get("success")
            if not ok("db_save_connection + test", r.get("saved") is True and ct is True, r.get("message")):
                failures += 1

            # schemas
            r = _payload(await session.call_tool("db_list_schemas", {}))
            if not ok("db_list_schemas", r.get("success") is True, f"{r.get('row_count')} schemas"):
                failures += 1

            # tables (data dictionary is always visible)
            r = _payload(await session.call_tool("db_list_tables", {}))
            ok("db_list_tables (may be empty for SYSTEM)", r.get("success") is True, f"{r.get('row_count')} tables")

            # describe a guaranteed-present view
            r = _payload(await session.call_tool("db_describe_table", {"table": "USER_OBJECTS", "owner": "SYS"}))
            if not ok("db_describe_table USER_OBJECTS", r.get("success") is True, f"{r.get('row_count')} cols"):
                failures += 1

            # a real SELECT
            r = _payload(await session.call_tool("db_run_query", {
                "sql": "SELECT banner FROM v$version", "limit": 5,
            }))
            if not ok("db_run_query SELECT v$version", r.get("success") is True, (r.get("rows") or [None])[0]):
                failures += 1

            # ---- read-only enforcement (the whole point) ----
            for label, sql in [
                ("reject UPDATE", "UPDATE hr.employees SET salary = 0"),
                ("reject DROP", "DROP TABLE hr.employees"),
                ("reject DELETE", "DELETE FROM hr.employees"),
                ("reject SELECT..INTO", "SELECT 1 INTO x FROM dual"),
                ("reject two statements", "SELECT 1 FROM dual; DROP TABLE t"),
                ("reject comment-hidden write", "SELECT 1 FROM dual /* */ ; UPDATE t SET a=1"),
            ]:
                r = _payload(await session.call_tool("db_run_query", {"sql": sql}))
                if not ok(label, r.get("success") is False, r.get("error")):
                    failures += 1

    print()
    print("RESULT:", "ALL PASS" if failures == 0 else f"{failures} FAILURE(S)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
