"""SSH Connection Manager for RHEL MCP Server.

Handles Paramiko SSH client connections, authentication (password/keys),
reconnection, connection caching, and remote command execution.
"""

import io
import time
from typing import Dict, Optional, Tuple
import paramiko

from rhel_mcp.models import HostProfile, ConnectionTestResult, CommandResult


def _load_pkey_from_str(key_str: str, passphrase: Optional[str] = None) -> paramiko.PKey:
    """Attempt to parse a private key string using various key algorithms."""
    key_str = key_str.strip()
    key_classes = [
        paramiko.RSAKey,
        paramiko.Ed25519Key,
        paramiko.ECDSAKey,
    ]
    last_err = None
    for cls in key_classes:
        try:
            f = io.StringIO(key_str)
            return cls.from_private_key(f, password=passphrase)
        except Exception as e:
            last_err = e
            continue
    raise ValueError(f"Could not parse private key (tried RSA, Ed25519, ECDSA): {last_err}")


class SSHManager:
    """Manages active SSH client sessions to remote RHEL hosts."""

    def __init__(self):
        self._clients: Dict[str, paramiko.SSHClient] = {}

    def _get_cache_key(self, profile: HostProfile) -> str:
        return f"{profile.username}@{profile.host}:{profile.port}"

    def connect(self, profile: HostProfile, timeout: int = 10) -> paramiko.SSHClient:
        """Get or establish an active SSH client connection for the given profile."""
        cache_key = self._get_cache_key(profile)

        # Check existing connection
        if cache_key in self._clients:
            client = self._clients[cache_key]
            transport = client.get_transport()
            if transport and transport.is_active():
                return client
            else:
                try:
                    client.close()
                except Exception:
                    pass
                del self._clients[cache_key]

        # Establish new connection
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        connect_kwargs = {
            "hostname": profile.host,
            "port": profile.port,
            "username": profile.username,
            "timeout": timeout,
            "banner_timeout": 15,
            "auth_timeout": 15,
        }

        # Auth options
        if profile.key_data:
            pkey = _load_pkey_from_str(profile.key_data, profile.passphrase)
            connect_kwargs["pkey"] = pkey
        elif profile.key_path:
            import os
            connect_kwargs["key_filename"] = os.path.expanduser(profile.key_path)
            if profile.passphrase:
                connect_kwargs["passphrase"] = profile.passphrase
        elif profile.password:
            connect_kwargs["password"] = profile.password
            connect_kwargs["look_for_keys"] = False
            connect_kwargs["allow_agent"] = False

        client.connect(**connect_kwargs)

        # Enable keep-alive
        transport = client.get_transport()
        if transport:
            transport.set_keepalive(30)

        self._clients[cache_key] = client
        return client

    def test_connection(self, profile: HostProfile, timeout: int = 10) -> ConnectionTestResult:
        """Test connection to a host and return diagnostic info."""
        start_time = time.perf_counter()
        try:
            client = self.connect(profile, timeout=timeout)
            latency_ms = (time.perf_counter() - start_time) * 1000

            # Fetch diagnostic info
            def _quick_cmd(cmd: str) -> str:
                try:
                    _, stdout, _ = client.exec_command(cmd, timeout=5)
                    return stdout.read().decode("utf-8", errors="replace").strip()
                except Exception:
                    return ""

            hostname = _quick_cmd("uname -n")
            kernel = _quick_cmd("uname -r")
            
            # Read RHEL release
            os_release = _quick_cmd("cat /etc/redhat-release")
            if not os_release:
                os_release = _quick_cmd("grep -E '^(PRETTY_NAME|NAME)=' /etc/os-release | head -n1 | cut -d= -f2 | tr -d '\"'")

            uptime = _quick_cmd("uptime -p")
            if not uptime:
                uptime = _quick_cmd("uptime")

            return ConnectionTestResult(
                success=True,
                alias=profile.alias,
                host=profile.host,
                port=profile.port,
                username=profile.username,
                latency_ms=round(latency_ms, 2),
                hostname=hostname or profile.host,
                os_release=os_release or "Linux (RHEL-compatible)",
                kernel=kernel or None,
                uptime=uptime or None,
                error=None,
            )
        except Exception as e:
            return ConnectionTestResult(
                success=False,
                alias=profile.alias,
                host=profile.host,
                port=profile.port,
                username=profile.username,
                latency_ms=None,
                hostname=None,
                os_release=None,
                kernel=None,
                uptime=None,
                error=str(e),
            )

    def run_command(
        self,
        profile: HostProfile,
        command: str,
        timeout: int = 60,
    ) -> CommandResult:
        """Run a shell command on the remote RHEL host."""
        client = self.connect(profile)
        start_time = time.perf_counter()

        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        stdout_bytes = stdout.read()
        stderr_bytes = stderr.read()
        exit_code = stdout.channel.recv_exit_status()
        duration_ms = (time.perf_counter() - start_time) * 1000

        return CommandResult(
            command=command,
            exit_code=exit_code,
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            duration_ms=round(duration_ms, 2),
            alias=profile.alias,
            host=profile.host,
        )

    def close_all(self) -> None:
        """Close all active SSH connections."""
        for client in self._clients.values():
            try:
                client.close()
            except Exception:
                pass
        self._clients.clear()

    def close_for_profile(self, profile: HostProfile) -> None:
        """Close SSH connection for a specific profile."""
        cache_key = self._get_cache_key(profile)
        if cache_key in self._clients:
            try:
                self._clients[cache_key].close()
            except Exception:
                pass
            del self._clients[cache_key]
