"""Data models for the Windows Server Connector MCP Server."""

from datetime import datetime, timezone
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field


class ConnectionProfile(BaseModel):
    """Configuration for a WinRM connection to a Windows host."""
    name: str = Field(..., description="Unique nickname or alias for this host (e.g., 'prod', 'iis-web', 'default')")
    host: str = Field(..., description="Hostname or IP address of the Windows server")
    port: int = Field(default=5985, description="WinRM port (default 5985 http, 5986 https)")
    username: str = Field(..., description="Windows login username (e.g., 'Administrator')")
    password: Optional[str] = Field(default=None, description="Windows password (encrypted when saved)")
    transport: str = Field(default="ntlm", description="WinRM transport ('ntlm', 'basic', 'kerberos', 'credssp')")
    use_https: bool = Field(default=False, description="Whether to connect over HTTPS (wsman over TLS)")
    is_active: bool = Field(default=False, description="Whether this is the currently active host")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_tested_status: Optional[str] = Field(default=None, description="'success', 'failed', or None")
    last_tested_at: Optional[str] = Field(default=None)

    @property
    def endpoint(self) -> str:
        """Build the WinRM wsman endpoint URL for this profile."""
        scheme = "https" if self.use_https else "http"
        return f"{scheme}://{self.host}:{self.port}/wsman"

    def to_safe_dict(self) -> Dict[str, Any]:
        """Return the profile with sensitive credentials masked."""
        return {
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "transport": self.transport,
            "use_https": self.use_https,
            "endpoint": self.endpoint,
            "has_password": bool(self.password),
            "is_active": self.is_active,
            "last_tested_status": self.last_tested_status,
            "last_tested_at": self.last_tested_at,
        }


class ConnectionTestResult(BaseModel):
    """Result of testing a WinRM connection to a Windows host."""
    success: bool
    name: Optional[str] = None
    host: str
    port: int
    username: str
    latency_ms: Optional[float] = None
    os_name: Optional[str] = None
    os_version: Optional[str] = None
    hostname: Optional[str] = None
    powershell_version: Optional[str] = None
    error: Optional[str] = None


class CommandResult(BaseModel):
    """Result of running a PowerShell script on a Windows host."""
    script: str
    status_code: int
    stdout: str
    stderr: str
    duration_ms: float
    name: Optional[str] = None
    host: str
