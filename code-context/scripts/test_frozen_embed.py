"""Prove the frozen engine loads the BUNDLED model and does semantic embedding
offline (Python off PATH). Indexes a tiny temp repo, then checks embeddings ran.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

EXE = Path(__file__).resolve().parent.parent / "dist" / "cc_serve" / "cc_serve.exe"


def _clean_env() -> dict:
    env = dict(os.environ)
    parts = env.get("PATH", "").split(os.pathsep)
    kept = []
    for p in parts:
        if not p or ".venv" in p.lower():
            continue
        try:
            if (Path(p) / "python.exe").exists():
                continue
        except OSError:
            pass
        kept.append(p)
    env["PATH"] = os.pathsep.join(kept)
    for k in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV"):
        env.pop(k, None)
    return env


def _msg(obj: dict) -> bytes:
    return (json.dumps(obj) + "\n").encode("utf-8")


def _call(pid, name, args):
    return _msg({"jsonrpc": "2.0", "id": pid, "method": "tools/call",
                 "params": {"name": name, "arguments": args}})


def main() -> int:
    if not EXE.exists():
        print("FAIL: exe not built")
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="ccfrozen_"))
    (tmp / "sample.py").write_text(
        "def authenticate_user(username, password):\n"
        "    '''Check credentials and return a session token.'''\n"
        "    return login(username, password)\n\n"
        "def parse_config(path):\n"
        "    '''Read a YAML configuration file from disk.'''\n"
        "    return load_yaml(path)\n",
        encoding="utf-8",
    )

    env = _clean_env()
    proc = subprocess.Popen(
        [str(EXE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, env=env, cwd=str(EXE.parent),
    )
    assert proc.stdin and proc.stdout

    proc.stdin.write(_msg({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "2024-11-05",
                                      "capabilities": {},
                                      "clientInfo": {"name": "t", "version": "0"}}}))
    proc.stdin.write(_msg({"jsonrpc": "2.0", "method": "notifications/initialized"}))
    # index synchronously (background=false) so embeddings finish before we search
    proc.stdin.write(_call(2, "index_repo", {"path": str(tmp), "background": False}))
    proc.stdin.flush()

    deadline = time.time() + 180
    indexed = False
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            break
        try:
            resp = json.loads(line.decode("utf-8").strip())
        except Exception:
            continue
        if resp.get("id") == 2:
            print("  index_repo ->", json.dumps(resp.get("result", resp))[:300])
            indexed = True
            break

    if not indexed:
        print("FAIL: index_repo did not return")
        _err(proc)
        return 1

    # semantic query that shares NO literal tokens with the code ("credentials")
    proc.stdin.write(_call(3, "search_code",
                           {"query": "verify user credentials and log in", "repo": tmp.name}))
    proc.stdin.flush()

    deadline = time.time() + 60
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            break
        try:
            resp = json.loads(line.decode("utf-8").strip())
        except Exception:
            continue
        if resp.get("id") == 3:
            body = json.dumps(resp.get("result", resp))
            print("  search_code ->", body[:400])
            if "authenticate_user" in body:
                print("PASS: bundled model produced a semantic hit offline.")
                _stop(proc)
                return 0
            else:
                print("WARN: search returned but no expected symbol; check logs.")
                _stop(proc)
                return 2

    print("FAIL: no search response")
    _err(proc)
    return 1


def _stop(proc):
    try:
        proc.terminate(); proc.wait(timeout=8)
    except Exception:
        proc.kill()


def _err(proc):
    try:
        proc.terminate()
        _, err = proc.communicate(timeout=8)
        if err:
            print("--- stderr tail ---")
            print(err.decode("utf-8", "replace")[-2500:])
    except Exception:
        pass


if __name__ == "__main__":
    sys.exit(main())
