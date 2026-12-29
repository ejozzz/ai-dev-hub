"""db-connector MCP Server - Entry point and tool definitions.

A read-only Oracle & MongoDB database MCP server. It can save multiple named
connections (encrypted at rest) and run read-only queries so an AI agent can
justify source code against the actual table/collection data. It can never
write, update, or delete.
"""

from typing import Optional, Dict, Any
from mcp.server.mcpserver import MCPServer

from db_connector.credential_store import CredentialStore
from db_connector.mongo_client import MongoManager, parse_mongo_uri_display
from db_connector.oracle_client import OracleManager
from db_connector.models import ConnectionProfile
from db_connector.query_guard import QueryGuardError

# Initialize MCPServer and services
app = MCPServer("db-connector")
store = CredentialStore()
oracle = OracleManager()
mongo = MongoManager()


def _manager_for(profile: ConnectionProfile):
    return mongo if profile.db_type == "mongodb" else oracle


def _is_mongo_uri(uri: Optional[str]) -> bool:
    if not uri:
        return False
    lower = uri.strip().lower()
    return lower.startswith("mongodb://") or lower.startswith("mongodb+srv://")


@app.tool()
def db_save_connection(
    name: str,
    host: str = "",
    service_name: str = "",
    username: str = "",
    password: Optional[str] = None,
    port: Optional[int] = None,
    set_active: bool = True,
    test_now: bool = True,
    db_type: str = "oracle",
    connection_uri: Optional[str] = None,
    auth_source: Optional[str] = None,
    tls: bool = False,
) -> Dict[str, Any]:
    """Save or update a named read-only Oracle or MongoDB connection.

    Credentials (password and connection_uri) are encrypted and saved to local
    storage (~/.db_connector/connections.json). You do NOT need to restart the
    MCP server after adding or updating a connection.

    Args:
        name: Nickname/label for this connection (e.g. 'prod-ora', 'dev-mongo')
        host: Hostname or IP address (optional for MongoDB when connection_uri is provided)
        service_name: Oracle service name (e.g. 'ORCLPDB1') or MongoDB default database name
        username: Database login username (use a read-only account)
        password: Database password (optional for unauthenticated/URI MongoDB connections)
        port: Database port (default 1521 for Oracle, 27017 for MongoDB)
        set_active: Whether to set this connection as the active target (default True)
        test_now: Immediately test the connection after saving (default True)
        db_type: Engine type: 'oracle' (default) or 'mongodb'
        connection_uri: Optional MongoDB connection URI (mongodb:// or mongodb+srv://)
        auth_source: Optional MongoDB authSource database (e.g. 'admin')
        tls: Enable TLS/SSL for host/port MongoDB connections
    """
    normalized_type = (db_type or "oracle").strip().lower()
    if _is_mongo_uri(connection_uri):
        normalized_type = "mongodb"

    if normalized_type not in ("oracle", "mongodb"):
        return {
            "saved": False,
            "error": f"Unsupported db_type '{db_type}'. Expected 'oracle' or 'mongodb'.",
        }

    resolved_host = (host or "").strip()
    resolved_service = (service_name or "").strip()
    resolved_port = port

    if normalized_type == "oracle":
        if not resolved_host or not resolved_service or not (username or "").strip():
            return {
                "saved": False,
                "error": "Oracle connections require 'host', 'service_name', and 'username'.",
            }
        if resolved_port is None:
            resolved_port = 1521
    else:
        has_uri = bool(connection_uri and connection_uri.strip())
        if not has_uri and not resolved_host:
            return {
                "saved": False,
                "error": "MongoDB connections require either 'connection_uri' or 'host'.",
            }
        if has_uri:
            uri_host, uri_port, uri_db = parse_mongo_uri_display(connection_uri.strip())
            if not resolved_host:
                resolved_host = uri_host
            if not resolved_service:
                resolved_service = uri_db
            if resolved_port is None:
                resolved_port = uri_port
        elif resolved_port is None:
            resolved_port = 27017

    profile = store.save_connection(
        name=name,
        host=resolved_host,
        port=resolved_port,
        service_name=resolved_service,
        username=username,
        password=password,
        set_active=set_active,
        db_type=normalized_type,
        connection_uri=connection_uri,
        auth_source=auth_source,
        tls=tls,
    )

    if profile.db_type == "mongodb":
        target = (
            profile.masked_uri()
            if profile.connection_uri
            else f"{profile.host}:{profile.port}/{profile.service_name}"
        )
        msg = f"Successfully saved MongoDB connection '{profile.name}' ({target})."
    else:
        msg = (
            f"Successfully saved Oracle connection '{profile.name}' "
            f"({profile.username}@{profile.host}:{profile.port}/{profile.service_name})."
        )

    result: Dict[str, Any] = {
        "saved": True,
        "profile": profile.to_safe_dict(),
        "message": msg,
    }

    if test_now:
        test_res = _manager_for(profile).test_connection(profile)
        store.update_test_status(profile.name, test_res.success)
        result["connection_test"] = test_res.model_dump()
        if test_res.success:
            result["message"] += f" Connection test PASSED (latency: {test_res.latency_ms}ms)."
        else:
            result["message"] += f" Connection test FAILED: {test_res.error}"

    return result


@app.tool()
def db_list_connections() -> Dict[str, Any]:
    """List all saved Oracle and MongoDB connection profiles.

    Displays each connection's name, db_type, host, port, service/database name,
    username, masked URI, active status, and last test status. Secrets are masked.
    """
    profiles = store.list_connections()
    active_profile = store.get_connection()
    return {
        "total_connections": len(profiles),
        "active_name": active_profile.name if active_profile else None,
        "connections": [p.to_safe_dict() for p in profiles],
    }


@app.tool()
def db_set_active_connection(name: str) -> Dict[str, Any]:
    """Set the active database connection by its name.

    Subsequent queries will target this connection by default.

    Args:
        name: The name of the saved connection to set as active.
    """
    success = store.set_active_connection(name)
    if not success:
        return {
            "success": False,
            "error": f"Connection '{name}' not found. Use 'db_list_connections' to see available connections.",
        }
    profile = store.get_connection(name)
    return {
        "success": True,
        "active_connection": profile.to_safe_dict() if profile else None,
        "message": f"Active connection set to '{name}'.",
    }


@app.tool()
def db_remove_connection(name: str) -> Dict[str, Any]:
    """Remove a saved database connection and close its active session.

    Args:
        name: The name of the connection to remove.
    """
    profile = store.get_connection(name)
    if profile:
        _manager_for(profile).close_for_profile(profile)

    success = store.remove_connection(name)
    if not success:
        return {"success": False, "error": f"Connection '{name}' not found."}

    return {"success": True, "message": f"Connection '{name}' removed successfully."}


@app.tool()
def db_test_connection(
    name: Optional[str] = None,
    host: Optional[str] = None,
    service_name: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    port: Optional[int] = None,
    db_type: str = "oracle",
    connection_uri: Optional[str] = None,
    auth_source: Optional[str] = None,
    tls: bool = False,
) -> Dict[str, Any]:
    """Test connectivity to an Oracle or MongoDB database.

    Can test either:
    1. An existing saved connection by 'name' (or the active connection if all arguments are empty).
    2. An ad-hoc Oracle target ('host', 'service_name', 'username', 'password').
    3. An ad-hoc MongoDB target (db_type='mongodb' with 'connection_uri' or 'host').

    Returns diagnostic info: database version and latency.
    """
    normalized_type = (db_type or "oracle").strip().lower()
    if _is_mongo_uri(connection_uri):
        normalized_type = "mongodb"

    if normalized_type == "mongodb" and (connection_uri or host):
        resolved_host = (host or "").strip()
        resolved_service = (service_name or "").strip()
        resolved_port = port if port is not None else 27017
        if connection_uri:
            uri_host, uri_port, uri_db = parse_mongo_uri_display(connection_uri.strip())
            resolved_host = resolved_host or uri_host
            resolved_service = resolved_service or uri_db
            resolved_port = port if port is not None else uri_port
        test_profile = ConnectionProfile(
            name=name or "temp_test",
            db_type="mongodb",
            host=resolved_host,
            port=resolved_port,
            service_name=resolved_service,
            username=(username or "").strip(),
            password=password,
            connection_uri=connection_uri.strip() if connection_uri else None,
            auth_source=auth_source,
            tls=tls,
        )
    elif host and service_name and username:
        test_profile = ConnectionProfile(
            name=name or "temp_test",
            db_type="oracle",
            host=host,
            port=port if port is not None else 1521,
            service_name=service_name,
            username=username,
            password=password,
        )
    else:
        test_profile = store.get_connection(name)
        if not test_profile:
            return {
                "success": False,
                "error": f"No connection found for '{name or 'active'}'. Save one first with 'db_save_connection'.",
            }

    res = _manager_for(test_profile).test_connection(test_profile)
    if test_profile.name and test_profile.name != "temp_test":
        store.update_test_status(test_profile.name, res.success)

    return res.model_dump()


@app.tool()
def db_run_query(
    sql: str,
    name: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """Run a read-only query against an Oracle or MongoDB database.

    - Oracle: single SELECT or WITH statement. Writes, DDL, DCL, multi-statement
      batches, and SELECT ... INTO are rejected.
    - MongoDB: JSON query descriptor supporting only 'find', 'aggregate',
      'count', and 'distinct'. '$out', '$merge', '$where', '$function', and
      '$accumulator' are recursively rejected. Example:
      {"collection": "orders", "operation": "find", "filter": {"status": "OPEN"}}

    Results are row/document-capped (default 100, max 1000).

    Args:
        sql: Oracle SQL query or MongoDB JSON query descriptor.
        name: Optional connection name. If omitted, uses the active connection.
        limit: Maximum rows/documents to return (clamped to 1..1000, default 100).
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No database connection configured. Please run 'db_save_connection' first.",
        }

    try:
        qr = _manager_for(profile).run_query(profile, sql, limit=limit)
        return {
            "success": True,
            "db_type": profile.db_type,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "duration_ms": qr.duration_ms,
            "name": profile.name,
        }
    except QueryGuardError as e:
        return {"success": False, "db_type": profile.db_type, "error": str(e)}
    except Exception as e:
        return {
            "success": False,
            "db_type": profile.db_type,
            "error": str(e),
            "name": profile.name,
        }


@app.tool()
def db_list_tables(
    name: Optional[str] = None,
    owner: Optional[str] = None,
) -> Dict[str, Any]:
    """List Oracle tables (ALL_TABLES) or MongoDB collections.

    Args:
        name: Optional connection name. If omitted, uses the active connection.
        owner: Optional Oracle schema/owner or MongoDB database name to filter by.
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No database connection configured. Please run 'db_save_connection' first.",
        }
    try:
        qr = _manager_for(profile).list_tables(profile, owner=owner)
        return {
            "success": True,
            "db_type": profile.db_type,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "name": profile.name,
        }
    except Exception as e:
        return {"success": False, "db_type": profile.db_type, "error": str(e), "name": profile.name}


@app.tool()
def db_describe_table(
    table: str,
    name: Optional[str] = None,
    owner: Optional[str] = None,
) -> Dict[str, Any]:
    """Describe Oracle table columns (ALL_TAB_COLUMNS) or infer MongoDB collection fields by sampling documents.

    Args:
        table: The Oracle table name or MongoDB collection name to describe.
        name: Optional connection name. If omitted, uses the active connection.
        owner: Optional Oracle schema/owner or MongoDB database name.
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No database connection configured. Please run 'db_save_connection' first.",
        }
    try:
        qr = _manager_for(profile).describe_table(profile, table, owner=owner)
        return {
            "success": True,
            "db_type": profile.db_type,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "name": profile.name,
        }
    except Exception as e:
        return {"success": False, "db_type": profile.db_type, "error": str(e), "name": profile.name}


@app.tool()
def db_list_schemas(name: Optional[str] = None) -> Dict[str, Any]:
    """List Oracle schemas (ALL_USERS) or MongoDB databases.

    Args:
        name: Optional connection name. If omitted, uses the active connection.
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No database connection configured. Please run 'db_save_connection' first.",
        }
    try:
        qr = _manager_for(profile).list_schemas(profile)
        return {
            "success": True,
            "db_type": profile.db_type,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "name": profile.name,
        }
    except Exception as e:
        return {"success": False, "db_type": profile.db_type, "error": str(e), "name": profile.name}


def main():
    """Main entrypoint for the MCP server."""
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
