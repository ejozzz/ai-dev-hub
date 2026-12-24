"""Ultra-fast local IPC daemon and client for host hooks.

Provides sub-millisecond hook event processing over loopback TCP with
session token authentication and automatic fail-open fallback.
"""
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
from typing import Any

from mcp_memory.config import settings

logger = logging.getLogger(__name__)

IPC_FILENAME = 'ipc.json'
DEFAULT_IPC_TIMEOUT = 1.0


def get_ipc_file(data_dir: Path | None = None) -> Path:
    if data_dir is not None:
        base = data_dir
    elif os.environ.get('DATA_DIR'):
        base = Path(os.environ['DATA_DIR'])
    elif os.environ.get('MCP_MEMORY_DIR'):
        base = Path(os.environ['MCP_MEMORY_DIR'])
    else:
        base = settings.data_dir
    return Path(base) / IPC_FILENAME


@dataclass
class IPCServerInfo:
    pid: int
    host: str
    port: int
    token: str
    started_at: float


class IPCServer:
    def __init__(self, engine=None, host: str = '127.0.0.1', port: int = 0, data_dir: Path | None = None):
        self.engine = engine
        self.host = host
        self.port = port
        if data_dir is not None:
            self.data_dir = Path(data_dir)
        elif os.environ.get('DATA_DIR'):
            self.data_dir = Path(os.environ['DATA_DIR'])
        elif os.environ.get('MCP_MEMORY_DIR'):
            self.data_dir = Path(os.environ['MCP_MEMORY_DIR'])
        else:
            self.data_dir = settings.data_dir
        self.ipc_file = self.data_dir / IPC_FILENAME
        self.token = secrets.token_hex(16)
        self.sock: socket.socket | None = None
        self.thread: threading.Thread | None = None
        self.running = False
        self._lock = threading.Lock()

    def start(self):
        with self._lock:
            if self.running:
                return self
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind((self.host, self.port))
            self.sock.listen(16)
            self.sock.settimeout(0.5)
            self.port = self.sock.getsockname()[1]
            self.running = True

            info = {
                'pid': os.getpid(),
                'host': self.host,
                'port': self.port,
                'token': self.token,
                'started_at': time.time()
            }
            tmp_file = self.ipc_file.with_suffix('.tmp')
            tmp_file.write_text(json.dumps(info), encoding='utf-8')
            tmp_file.replace(self.ipc_file)

            self.thread = threading.Thread(target=self._serve, name='mcp-memory-ipc', daemon=True)
            self.thread.start()
            return self

    def _serve(self):
        while self.running:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except Exception:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket):
        try:
            conn.settimeout(2.0)
            data_chunks = []
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data_chunks.append(chunk)
                if b'\n' in chunk:
                    break
            if not data_chunks:
                return

            raw_str = b''.join(data_chunks).decode('utf-8', errors='replace').strip()
            if not raw_str:
                return

            req = json.loads(raw_str)
            if req.get('token') != self.token:
                conn.sendall(json.dumps({'status': 'error', 'error': 'unauthorized'}).encode('utf-8') + b'\n')
                return

            host = req.get('host')
            event_name = req.get('event')
            raw = req.get('raw')

            if not self.engine:
                from mcp_memory.engine import MemoryEngine
                self.engine = MemoryEngine()

            from mcp_memory.hooks import handle, format_context, normalize
            context = handle(host, raw, self.engine, event_name)
            norm = normalize(host, raw, event_name)
            actual_event = norm.get('event', event_name)
            formatted = format_context(host, actual_event, context)

            resp = {
                'status': 'ok',
                'context': context,
                'formatted': formatted,
                'event': actual_event
            }
            conn.sendall(json.dumps(resp).encode('utf-8') + b'\n')
        except Exception as err:
            try:
                conn.sendall(json.dumps({'status': 'error', 'error': str(err)}).encode('utf-8') + b'\n')
            except Exception:
                pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def stop(self):
        with self._lock:
            if not self.running:
                return
            self.running = False
            if self.sock:
                try:
                    self.sock.close()
                except Exception:
                    pass
                self.sock = None
            if self.ipc_file.exists():
                try:
                    data = json.loads(self.ipc_file.read_text(encoding='utf-8'))
                    if data.get('pid') == os.getpid():
                        self.ipc_file.unlink(missing_ok=True)
                except Exception:
                    self.ipc_file.unlink(missing_ok=True)


def dispatch_hook_via_ipc(host: str, event: str | None, raw: dict, data_dir: Path | None = None, timeout: float = DEFAULT_IPC_TIMEOUT) -> str | None:
    """Attempt fast IPC dispatch to a running mcp-memory server or daemon.

    Returns formatted string response on success, or None if IPC is unavailable.
    """
    ipc_file = get_ipc_file(data_dir)
    if not ipc_file.exists():
        return None
    try:
        data = json.loads(ipc_file.read_text(encoding='utf-8'))
        port = int(data['port'])
        token = data['token']
        target_host = data.get('host', '127.0.0.1')

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect((target_host, port))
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
            if not chunks:
                return None
            res = json.loads(b''.join(chunks).decode('utf-8', errors='replace').strip())
            if res.get('status') == 'ok':
                return res.get('formatted')
    except Exception:
        return None
    return None
