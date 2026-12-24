"""Absolute-path entry point for source installs; works without editable installation.

Includes ultra-lightweight stdlib-only fast path for running IPC servers to eliminate
cold-start interpreter module import overhead.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import sys


def _fast_ipc_dispatch(host, event):
    data_dir_env = os.environ.get('DATA_DIR') or os.environ.get('MCP_MEMORY_DIR')
    if data_dir_env:
        ipc_file = Path(data_dir_env) / 'ipc.json'
    else:
        ipc_file = Path.home() / '.mcp_memory' / 'ipc.json'
    if not ipc_file.exists():
        return None
    try:
        info = json.loads(ipc_file.read_text(encoding='utf-8'))
        port = int(info['port'])
        token = info['token']
        target_host = info.get('host', '127.0.0.1')

        # Test socket connection first BEFORE reading stdin, so stdin is preserved if IPC server is unavailable
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        s.connect((target_host, port))

        raw_bytes = sys.stdin.buffer.read(65536 + 1)
        if len(raw_bytes) > 65536:
            s.close()
            return None
        raw = json.loads(raw_bytes.decode('utf-8-sig'))
        if not isinstance(raw, dict):
            s.close()
            return None

        payload = json.dumps({'token': token, 'host': host, 'event': event, 'raw': raw})
        s.sendall(payload.encode('utf-8') + b'\n')
        chunks = []
        while True:
            chunk = s.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
            if b'\n' in chunk:
                break
        s.close()
        if not chunks:
            return None
        res = json.loads(b''.join(chunks).decode('utf-8', errors='replace').strip())
        if res.get('status') == 'ok':
            return res.get('formatted')
    except Exception:
        return None
    return None


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', required=True)
    parser.add_argument('--event')
    args, _ = parser.parse_known_args()
    fast_output = _fast_ipc_dispatch(args.host, args.event)
    if fast_output is not None:
        print(fast_output)
        return 0
    from mcp_memory.hooks import main as fallback_main
    return fallback_main()


if __name__ == '__main__':
    raise SystemExit(run())
