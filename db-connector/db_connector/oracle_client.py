"""Oracle Connection Manager for the db-connector MCP Server.

Handles python-oracledb (THIN mode) connections, read-only transaction
enforcement, connection caching, and read-only query execution.
"""

import time
from typing import Dict, Optional
import oracledb

from db_connector.models import ConnectionProfile, ConnectionTestResult, QueryResult
from db_connector.query_guard import assert_read_only, apply_row_cap


class OracleManager:
    """Manages active read-only Oracle sessions keyed by connection target."""

    def __init__(self):
        self._clients: Dict[str, "oracledb.Connection"] = {}

    def _get_cache_key(self, profile: ConnectionProfile) -> str:
        return f"{profile.username}@{profile.host}:{profile.port}/{profile.service_name}"

    def _dsn(self, profile: ConnectionProfile) -> str:
        return f"{profile.host}:{profile.port}/{profile.service_name}"

    def connect(self, profile: ConnectionProfile) -> "oracledb.Connection":
        """Get or establish an active read-only Oracle connection for the profile."""
        cache_key = self._get_cache_key(profile)

        # Reuse an existing healthy connection
        if cache_key in self._clients:
            conn = self._clients[cache_key]
            try:
                conn.ping()
                return conn
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
                del self._clients[cache_key]

        # Establish a new THIN-mode connection
        conn = oracledb.connect(
            user=profile.username,
            password=profile.password,
            dsn=self._dsn(profile),
        )

        # Enforce read-only at the transaction level (second read-only layer)
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")

        self._clients[cache_key] = conn
        return conn

    def test_connection(self, profile: ConnectionProfile) -> ConnectionTestResult:
        """Test connectivity to the Oracle database and return diagnostic info."""
        start_time = time.perf_counter()
        try:
            conn = self.connect(profile)
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM dual")
                cur.fetchone()
            latency_ms = (time.perf_counter() - start_time) * 1000

            db_version = None
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT banner FROM v$version")
                    row = cur.fetchone()
                    if row:
                        db_version = row[0]
            except Exception:
                db_version = None

            return ConnectionTestResult(
                success=True,
                name=profile.name,
                host=profile.host,
                port=profile.port,
                service_name=profile.service_name,
                username=profile.username,
                latency_ms=round(latency_ms, 2),
                db_version=db_version,
                error=None,
            )
        except Exception as e:
            return ConnectionTestResult(
                success=False,
                name=profile.name,
                host=profile.host,
                port=profile.port,
                service_name=profile.service_name,
                username=profile.username,
                latency_ms=None,
                db_version=None,
                error=str(e),
            )

    def run_query(self, profile: ConnectionProfile, sql: str, limit: int = 100) -> QueryResult:
        """Run a read-only query, enforcing the in-code guard and a row cap."""
        assert_read_only(sql)
        capped = apply_row_cap(sql, limit)

        try:
            cap_value = int(limit)
        except (TypeError, ValueError):
            cap_value = 100
        cap_value = max(1, min(1000, cap_value))

        conn = self.connect(profile)
        start_time = time.perf_counter()
        with conn.cursor() as cur:
            cur.execute(capped)
            columns = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchall()
        duration_ms = (time.perf_counter() - start_time) * 1000

        normalized_rows = [list(r) for r in rows]
        return QueryResult(
            columns=columns,
            rows=normalized_rows,
            row_count=len(normalized_rows),
            truncated=len(normalized_rows) >= cap_value,
            duration_ms=round(duration_ms, 2),
        )

    def list_tables(self, profile: ConnectionProfile, owner: Optional[str] = None) -> QueryResult:
        """List tables visible to the connection, optionally filtered by owner."""
        if owner:
            sql = (
                "SELECT owner, table_name FROM all_tables "
                f"WHERE owner = '{owner.upper()}' ORDER BY owner, table_name"
            )
        else:
            sql = "SELECT owner, table_name FROM all_tables ORDER BY owner, table_name"
        return self.run_query(profile, sql, limit=1000)

    def describe_table(
        self, profile: ConnectionProfile, table: str, owner: Optional[str] = None
    ) -> QueryResult:
        """Describe the columns of a table via ALL_TAB_COLUMNS."""
        conditions = [f"table_name = '{table.upper()}'"]
        if owner:
            conditions.append(f"owner = '{owner.upper()}'")
        where = " AND ".join(conditions)
        sql = (
            "SELECT owner, column_name, data_type, data_length, nullable, column_id "
            f"FROM all_tab_columns WHERE {where} ORDER BY owner, column_id"
        )
        return self.run_query(profile, sql, limit=1000)

    def list_schemas(self, profile: ConnectionProfile) -> QueryResult:
        """List database schemas via ALL_USERS."""
        sql = "SELECT username FROM all_users ORDER BY username"
        return self.run_query(profile, sql, limit=1000)

    def close_all(self) -> None:
        """Close all active Oracle connections."""
        for conn in self._clients.values():
            try:
                conn.close()
            except Exception:
                pass
        self._clients.clear()

    def close_for_profile(self, profile: ConnectionProfile) -> None:
        """Close the Oracle connection for a specific profile."""
        cache_key = self._get_cache_key(profile)
        if cache_key in self._clients:
            try:
                self._clients[cache_key].close()
            except Exception:
                pass
            del self._clients[cache_key]
