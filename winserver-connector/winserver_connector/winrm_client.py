"""WinRM Connection Manager for the Windows Server Connector MCP Server.

Handles pywinrm session construction, authentication, session caching, and remote
PowerShell execution. pywinrm is effectively stateless per call, so the cache simply
holds configured Session objects keyed by profile identity.
"""

import time
from typing import Dict

import winrm

from winserver_connector.models import ConnectionProfile, ConnectionTestResult, CommandResult


def build_endpoint(host: str, port: int, use_https: bool) -> str:
    """Build the WinRM wsman endpoint URL."""
    scheme = "https" if use_https else "http"
    return f"{scheme}://{host}:{port}/wsman"


class WinRMManager:
    """Manages WinRM sessions to remote Windows hosts."""

    def __init__(self):
        self._sessions: Dict[str, "winrm.Session"] = {}

    def _get_cache_key(self, profile: ConnectionProfile) -> str:
        return f"{profile.username}@{profile.host}:{profile.port}:{'https' if profile.use_https else 'http'}"

    def _build_session(self, profile: ConnectionProfile) -> "winrm.Session":
        """Get or build a pywinrm Session for the given profile."""
        cache_key = self._get_cache_key(profile)
        if cache_key in self._sessions:
            return self._sessions[cache_key]

        endpoint = build_endpoint(profile.host, profile.port, profile.use_https)
        session = winrm.Session(
            endpoint,
            auth=(profile.username, profile.password or ""),
            transport=profile.transport,
            server_cert_validation="ignore",
        )
        self._sessions[cache_key] = session
        return session

    def test_connection(self, profile: ConnectionProfile) -> ConnectionTestResult:
        """Test connectivity to a host and return diagnostic info."""
        start_time = time.perf_counter()
        try:
            session = self._build_session(profile)
            probe = (
                "$os = (Get-CimInstance Win32_OperatingSystem);"
                "Write-Output \"HOSTNAME=$($env:COMPUTERNAME)\";"
                "Write-Output \"PSVERSION=$($PSVersionTable.PSVersion.ToString())\";"
                "Write-Output \"OSCAPTION=$($os.Caption)\";"
                "Write-Output \"OSVERSION=$($os.Version)\""
            )
            r = session.run_ps(probe)
            latency_ms = (time.perf_counter() - start_time) * 1000

            stdout = r.std_out.decode("utf-8", errors="replace")
            stderr = r.std_err.decode("utf-8", errors="replace")

            if r.status_code != 0 and not stdout.strip():
                return ConnectionTestResult(
                    success=False,
                    name=profile.name,
                    host=profile.host,
                    port=profile.port,
                    username=profile.username,
                    error=stderr.strip() or f"Probe exited with status {r.status_code}",
                )

            parsed = {}
            for line in stdout.splitlines():
                if "=" in line:
                    k, _, v = line.partition("=")
                    parsed[k.strip()] = v.strip()

            return ConnectionTestResult(
                success=True,
                name=profile.name,
                host=profile.host,
                port=profile.port,
                username=profile.username,
                latency_ms=round(latency_ms, 2),
                hostname=parsed.get("HOSTNAME") or profile.host,
                os_name=parsed.get("OSCAPTION") or "Windows",
                os_version=parsed.get("OSVERSION"),
                powershell_version=parsed.get("PSVERSION"),
                error=None,
            )
        except Exception as e:
            return ConnectionTestResult(
                success=False,
                name=profile.name,
                host=profile.host,
                port=profile.port,
                username=profile.username,
                error=str(e),
            )

    def run_ps(self, profile: ConnectionProfile, script: str, timeout: int = 60) -> CommandResult:
        """Run a PowerShell script on the remote Windows host.

        pywinrm does not expose a per-call timeout on run_ps; the timeout argument is
        recorded on the result and used by callers for context. Exceptions are caught
        and surfaced as a non-zero status so raw exceptions never leak.
        """
        start_time = time.perf_counter()
        try:
            session = self._build_session(profile)
            r = session.run_ps(script)
            duration_ms = (time.perf_counter() - start_time) * 1000
            return CommandResult(
                script=script,
                status_code=r.status_code,
                stdout=r.std_out.decode("utf-8", errors="replace"),
                stderr=r.std_err.decode("utf-8", errors="replace"),
                duration_ms=round(duration_ms, 2),
                name=profile.name,
                host=profile.host,
            )
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000
            return CommandResult(
                script=script,
                status_code=1,
                stdout="",
                stderr=str(e),
                duration_ms=round(duration_ms, 2),
                name=profile.name,
                host=profile.host,
            )

    def close_all(self) -> None:
        """Drop all cached sessions (pywinrm is stateless per call)."""
        self._sessions.clear()

    def close_for_profile(self, profile: ConnectionProfile) -> None:
        """Drop the cached session for a specific profile."""
        cache_key = self._get_cache_key(profile)
        self._sessions.pop(cache_key, None)
