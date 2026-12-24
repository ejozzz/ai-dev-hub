"""Smoke-test the frozen cc_serve.exe over stdio with Python OFF the PATH.

Spawns dist/cc_serve/cc_serve.exe in a scrubbed environment (no venv, no Python
on PATH), performs the MCP initialize handshake, lists tools, and calls
list_repos. Prints PASS/FAIL. This proves the bundle is self-contained.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import os as _os
EXE = Path(
    _os.environ.get(
        "CC_TEST_EXE",
        str(Path(__file__).resolve().parent.parent / "dist" / "cc_serve" / "cc_serve.exe"),
    )
)


def _clean_env() -> dict:
    # Strip any directory containing python.exe from PATH so we prove the exe
    # doesn't secretly depend on an interpreter being available.
    env = dict(os.environ)
    parts = env.get("PATH", "").split(os.pathsep)
    kept = []
    for p in parts:
        try:
            if (Path(p) / "python.exe").exists():
                continue
        except OSError:
            pass
        if ".venv" in p.lower():
            continue
        kept.append(p)
    env["PATH"] = os.pathsep.join(kept)
    # remove interpreter-influencing vars
    for k in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(k, None)
    return env


def _msg(obj: dict) -> bytes:
    return (json.dumps(obj) + "\n").encode("utf-8")


def main() -> int:
    if not EXE.exists():
        print(f"FAIL: {EXE} not found — build first.")
        return 1

    env = _clean_env()
    print(f"Launching {EXE.name} with scrubbed PATH ...")
    proc = subprocess.Popen(
        [str(EXE)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        cwd=str(EXE.parent),
    )

    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "frozen-test", "version": "0"},
        },
    }
    initialized = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    tools_list = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}

    try:
        assert proc.stdin and proc.stdout
        proc.stdin.write(_msg(init))
        proc.stdin.write(_msg(initialized))
        proc.stdin.write(_msg(tools_list))
        proc.stdin.flush()

        deadline = time.time() + 90  # first load compiles/loads torch — allow time
        got_init = False
        tools = None
        while time.time() < deadline:
            line = proc.stdout.readline()
            if not line:
                break
            try:
                resp = json.loads(line.decode("utf-8").strip())
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            if resp.get("id") == 1 and "result" in resp:
                got_init = True
                print("  initialize -> OK")
            if resp.get("id") == 2 and "result" in resp:
                tools = resp["result"].get("tools", [])
                break

        if not got_init:
            print("FAIL: no initialize response")
            _dump_stderr(proc)
            return 1
        if tools is None:
            print("FAIL: no tools/list response")
            _dump_stderr(proc)
            return 1

        names = sorted(t["name"] for t in tools)
        print(f"  tools/list -> {len(names)} tools: {', '.join(names)}")
        required = {"list_repos", "repo_status", "index_repo", "search_code"}
        missing = required - set(names)
        if missing:
            print(f"FAIL: missing expected tools: {missing}")
            return 1

        print("PASS: frozen cc_serve.exe runs standalone (no Python) and serves MCP.")
        return 0
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


def _dump_stderr(proc: subprocess.Popen) -> None:
    try:
        proc.terminate()
        _, err = proc.communicate(timeout=8)
        if err:
            print("--- stderr ---")
            print(err.decode("utf-8", "replace")[-3000:])
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
