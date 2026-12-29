"""Data models for the db-connector MCP Server."""

from datetime import datetime, timezone
import re
from typing import Optional, Dict, Any, List, Literal
from pydantic import BaseModel, Field

DbType = Literal["oracle", "mongodb"]

_URI_CREDS_RE = re.compile(r"^(mongodb(?:\+srv)?://)([^/@\s]+)@", re.IGNORECASE)


class ConnectionProfile(BaseModel):
    """Configuration for a read-only Oracle or MongoDB database connection."""
    name: str = Field(..., alias="name", description="Unique nickname or alias for this connection (e.g., 'prod-ora', 'dev-mongo', 'default')")
    db_type: DbType = Field(default="oracle", description="Database engine type: 'oracle' or 'mongodb'")
    host: str = Field(default="", description="Hostname or IP address of the database server")
    port: int = Field(default=1521, description="Database port (default 1521 for Oracle, 27017 for MongoDB)")
    service_name: str = Field(default="", description="Oracle service name (e.g., 'ORCLPDB1') or MongoDB default database name")
    username: str = Field(default="", description="Database login username (should be a read-only account)")
    password: Optional[str] = Field(default=None, description="Database password (encrypted when saved)")
    connection_uri: Optional[str] = Field(default=None, description="Optional MongoDB connection URI (encrypted when saved)")
    auth_source: Optional[str] = Field(default=None, description="Optional MongoDB authSource database")
    tls: bool = Field(default=False, description="Enable TLS/SSL for host/port MongoDB connections")
    is_active: bool = Field(default=False, description="Whether this is the currently active connection")
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_tested_status: Optional[str] = Field(default=None, description="'success', 'failed', or None")
    last_tested_at: Optional[str] = Field(default=None)

    model_config = {"populate_by_name": True}

    def masked_uri(self) -> Optional[str]:
        """Return connection_uri with userinfo credentials redacted."""
        if not self.connection_uri:
            return None
        return _URI_CREDS_RE.sub(r"\1***@", self.connection_uri)

    def to_safe_dict(self) -> Dict[str, Any]:
        """Return connection profile with secrets masked."""
        return {
            "name": self.name,
            "db_type": self.db_type,
            "host": self.host,
            "port": self.port,
            "service_name": self.service_name,
            "username": self.username,
            "has_password": bool(self.password),
            "has_connection_uri": bool(self.connection_uri),
            "masked_uri": self.masked_uri(),
            "auth_source": self.auth_source,
            "tls": self.tls,
            "is_active": self.is_active,
            "last_tested_status": self.last_tested_status,
            "last_tested_at": self.last_tested_at,
        }


class ConnectionTestResult(BaseModel):
    """Result of testing an Oracle or MongoDB database connection."""
    success: bool
    db_type: DbType = "oracle"
    name: Optional[str] = None
    host: str
    port: int
    service_name: str
    username: str
    latency_ms: Optional[float] = None
    db_version: Optional[str] = None
    error: Optional[str] = None


class QueryResult(BaseModel):
    """Result of running a read-only query against Oracle or MongoDB."""
    columns: List[str]
    rows: List[Any]
    row_count: int
    truncated: bool
    duration_ms: float
