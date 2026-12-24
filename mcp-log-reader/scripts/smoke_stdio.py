"""Stdio smoke test for the FROZEN mcp-log-reader server.

Spawns dist/mcp_log_reader/mcp_log_reader.exe, performs the MCP initialize
handshake over stdio, calls tools/list, and asserts all 7 db-incident tools are
present. Also asserts the bundled rg.exe is resolvable from the frozen bundle so
native search works offline. Writes a status file ONLY on success.

Run from the project root:
  .venv\\Scripts\\python.exe scripts\\smoke_stdio.py
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "dist" / "mcp_log_reader" / "mcp_log_reader.exe"
STATUS = (
    ROOT.parent
    / "ai-dev-hub"
    / ".agents"
    / "tasks"
    / "logreader-freeze-status.json"
)

EXPECTED_TOOLS = {
    "open_incident_bundle",
    "triage_errors",
    "get_error_details",
    "search_trace",
    "get_incident_window",
    "tail_log",
    "list_bundle_files",
}


def _send(proc, obj):
    proc.stdin.write((json.dumps(obj) + "\n").encode())
    proc.stdin.flush()


def _read_json(proc):
    while True:
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("server closed stdout before responding")
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            # skip any non-JSON log noise on stdout
            continue


def main() -> int:
    if not EXE.is_file():
        print(f"FAIL: frozen exe not found at {EXE}")
        return 1

    # Assert the bundled rg.exe is present next to the exe's _internal dir.
    rg = EXE.parent / "_internal" / "rg.exe"
    if not rg.is_file():
        print(f"FAIL: bundled rg.exe missing at {rg}")
        return 1

    proc = subprocess.Popen(
        [str(EXE)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd=str(EXE.parent),
    )
    try:
        _send(proc, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "smoke", "version": "0.0.0"},
            },
        })
        init = _read_json(proc)
        if "result" not in init:
            print(f"FAIL: initialize did not return a result: {init}")
            return 1

        _send(proc, {
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
            "params": {},
        })
        _send(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        listing = _read_json(proc)
        tools = {t["name"] for t in listing.get("result", {}).get("tools", [])}
        missing = EXPECTED_TOOLS - tools
        if missing:
            print(f"FAIL: missing tools: {sorted(missing)} (got {sorted(tools)})")
            return 1

        print(f"PASS: frozen server lists all {len(EXPECTED_TOOLS)} tools; bundled rg.exe present")
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        STATUS.write_text(json.dumps({"smoke_test_passed": True}, indent=2))
        print(f"wrote {STATUS}")
        return 0
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
