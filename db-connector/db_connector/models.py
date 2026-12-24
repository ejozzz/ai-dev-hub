"""Data models for the db-connector MCP Server."""

from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


class ConnectionProfile(BaseModel):
    """Configuration for a read-only Oracle database connection."""
    name: str = Field(..., alias="name", description="Unique nickname or alias for this connection (e.g., 'prod-ora', 'dev', 'default')")
    host: str = Field(..., description="Hostname or IP address of the Oracle database server")
    port: int = Field(default=1521, description="Oracle listener port (default 1521)")
    service_name: str = Field(..., description="Oracle service name (e.g., 'ORCLPDB1', 'XEPDB1')")
    username: str = Field(..., description="Database login username (should be a read-only account)")
    password: Optional[str] = Field(default=None, description="Database password (encrypted when saved)")
    is_active: bool = Field(default=False, description="Whether this is the currently active connection")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_tested_status: Optional[str] = Field(default=None, description="'success', 'failed', or None")
    last_tested_at: Optional[str] = Field(default=None)

    model_config = {"populate_by_name": True}

    def to_safe_dict(self) -> Dict[str, Any]:
        """Return connection profile with the password masked."""
        return {
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "service_name": self.service_name,
            "username": self.username,
            "has_password": bool(self.password),
            "is_active": self.is_active,
            "last_tested_status": self.last_tested_status,
            "last_tested_at": self.last_tested_at,
        }


class ConnectionTestResult(BaseModel):
    """Result of testing an Oracle database connection."""
    success: bool
    name: Optional[str] = None
    host: str
    port: int
    service_name: str
    username: str
    latency_ms: Optional[float] = None
    db_version: Optional[str] = None
    error: Optional[str] = None


class QueryResult(BaseModel):
    """Result of running a read-only query against Oracle."""
    columns: List[str]
    rows: List[Any]
    row_count: int
    truncated: bool
    duration_ms: float
