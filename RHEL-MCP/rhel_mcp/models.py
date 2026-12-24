"""Data models for RHEL MCP Server."""

from datetime import datetime, timezone
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field


class HostProfile(BaseModel):
    """Configuration for an SSH connection to a RHEL host."""
    alias: str = Field(..., description="Unique nickname or alias for this server (e.g., 'prod-rhel', 'dev', 'default')")
    host: str = Field(..., description="Hostname or IP address of the RHEL server")
    port: int = Field(default=22, description="SSH port (default 22)")
    username: str = Field(..., description="SSH login username (e.g., 'root', 'ec2-user')")
    password: Optional[str] = Field(default=None, description="SSH password (encrypted when saved)")
    key_path: Optional[str] = Field(default=None, description="Path to SSH private key file on the local machine")
    key_data: Optional[str] = Field(default=None, description="Raw private key content string (encrypted when saved)")
    passphrase: Optional[str] = Field(default=None, description="Passphrase for the encrypted private key if needed")
    is_active: bool = Field(default=False, description="Whether this is the currently active host")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_tested_status: Optional[str] = Field(default=None, description="'success', 'failed', or None")
    last_tested_at: Optional[str] = Field(default=None)

    def to_safe_dict(self) -> Dict[str, Any]:
        """Return host profile with sensitive credentials masked."""
        return {
            "alias": self.alias,
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "auth_method": "private_key" if (self.key_path or self.key_data) else ("password" if self.password else "agent/none"),
            "key_path": self.key_path if self.key_path else None,
            "has_key_data": bool(self.key_data),
            "has_password": bool(self.password),
            "is_active": self.is_active,
            "last_tested_status": self.last_tested_status,
            "last_tested_at": self.last_tested_at,
        }


class ConnectionTestResult(BaseModel):
    """Result of testing an SSH connection to RHEL."""
    success: bool
    alias: Optional[str] = None
    host: str
    port: int
    username: str
    latency_ms: Optional[float] = None
    hostname: Optional[str] = None
    os_release: Optional[str] = None
    kernel: Optional[str] = None
    uptime: Optional[str] = None
    error: Optional[str] = None


class CommandResult(BaseModel):
    """Result of running a command on RHEL."""
    command: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: float
    alias: Optional[str] = None
    host: str
