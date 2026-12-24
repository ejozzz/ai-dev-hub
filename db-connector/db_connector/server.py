"""db-connector MCP Server - Entry point and tool definitions.

A read-only Oracle database MCP server. It can save multiple named connections
(encrypted at rest) and run read-only queries so an AI agent can justify source
code against the actual table data. It can never write, update, or delete.
"""

from typing import Optional, Dict, Any
from mcp.server.mcpserver import MCPServer

from db_connector.credential_store import CredentialStore
from db_connector.oracle_client import OracleManager
from db_connector.models import ConnectionProfile
from db_connector.query_guard import QueryGuardError

# Initialize MCPServer and services
app = MCPServer("db-connector")
store = CredentialStore()
oracle = OracleManager()


@app.tool()
def db_save_connection(
    name: str,
    host: str,
    service_name: str,
    username: str,
    password: str,
    port: int = 1521,
    set_active: bool = True,
    test_now: bool = True,
) -> Dict[str, Any]:
    """Save or update a named read-only Oracle connection.

    Credentials are encrypted and saved to local storage (~/.db_connector/connections.json).
    You do NOT need to restart the MCP server after adding or updating a connection.

    Args:
        name: Nickname/label for this connection (e.g. 'prod', 'dev', 'default')
        host: Hostname or IP address of the Oracle database server
        service_name: Oracle service name (e.g. 'ORCLPDB1', 'XEPDB1')
        username: Database login username (use a read-only account)
        password: Database password
        port: Oracle listener port (default 1521)
        set_active: Whether to set this connection as the active target (default True)
        test_now: Immediately test the connection after saving (default True)
    """
    profile = store.save_connection(
        name=name,
        host=host,
        port=port,
        service_name=service_name,
        username=username,
        password=password,
        set_active=set_active,
    )

    result = {
        "saved": True,
        "profile": profile.to_safe_dict(),
        "message": f"Successfully saved connection '{profile.name}' ({profile.username}@{profile.host}:{profile.port}/{profile.service_name}).",
    }

    if test_now:
        test_res = oracle.test_connection(profile)
        store.update_test_status(profile.name, test_res.success)
        result["connection_test"] = test_res.model_dump()
        if test_res.success:
            result["message"] += f" Connection test PASSED (latency: {test_res.latency_ms}ms)."
        else:
            result["message"] += f" Connection test FAILED: {test_res.error}"

    return result


@app.tool()
def db_list_connections() -> Dict[str, Any]:
    """List all saved Oracle connection profiles.

    Displays each connection's name, host, port, service name, username, active
    status, and last test status. Passwords are masked for security.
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
    """Set the active Oracle connection by its name.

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
    """Remove a saved Oracle connection and close its active session.

    Args:
        name: The name of the connection to remove.
    """
    profile = store.get_connection(name)
    if profile:
        oracle.close_for_profile(profile)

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
    port: int = 1521,
) -> Dict[str, Any]:
    """Test connectivity to an Oracle database.

    Can test either:
    1. An existing saved connection by 'name' (or the active connection if all arguments are empty).
    2. An ad-hoc target without saving by providing 'host', 'service_name', 'username', and 'password'.

    Returns diagnostic info: database version and latency.
    """
    if host and service_name and username:
        test_profile = ConnectionProfile(
            name=name or "temp_test",
            host=host,
            port=port,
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

    res = oracle.test_connection(test_profile)
    if test_profile.name and test_profile.name != "temp_test":
        store.update_test_status(test_profile.name, res.success)

    return res.model_dump()


@app.tool()
def db_run_query(
    sql: str,
    name: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """Run a read-only SQL query against an Oracle database.

    Only a single SELECT or WITH statement is allowed. Writes, DDL, DCL,
    multi-statement batches, and SELECT ... INTO are rejected. Results are
    row-capped (default 100, max 1000).

    Args:
        sql: The read-only SQL query (single SELECT or WITH statement).
        name: Optional connection name. If omitted, uses the active connection.
        limit: Maximum rows to return (clamped to 1..1000, default 100).
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No Oracle connection configured. Please run 'db_save_connection' first.",
        }

    try:
        qr = oracle.run_query(profile, sql, limit=limit)
        return {
            "success": True,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "duration_ms": qr.duration_ms,
            "name": profile.name,
        }
    except QueryGuardError as e:
        return {"success": False, "error": str(e)}
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "name": profile.name,
        }


@app.tool()
def db_list_tables(
    name: Optional[str] = None,
    owner: Optional[str] = None,
) -> Dict[str, Any]:
    """List tables visible to the Oracle connection.

    Args:
        name: Optional connection name. If omitted, uses the active connection.
        owner: Optional schema/owner to filter by.
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No Oracle connection configured. Please run 'db_save_connection' first.",
        }
    try:
        qr = oracle.list_tables(profile, owner=owner)
        return {
            "success": True,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "name": profile.name,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "name": profile.name}


@app.tool()
def db_describe_table(
    table: str,
    name: Optional[str] = None,
    owner: Optional[str] = None,
) -> Dict[str, Any]:
    """Describe the columns of an Oracle table via ALL_TAB_COLUMNS.

    Args:
        table: The table name to describe.
        name: Optional connection name. If omitted, uses the active connection.
        owner: Optional schema/owner that owns the table.
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No Oracle connection configured. Please run 'db_save_connection' first.",
        }
    try:
        qr = oracle.describe_table(profile, table, owner=owner)
        return {
            "success": True,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "name": profile.name,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "name": profile.name}


@app.tool()
def db_list_schemas(name: Optional[str] = None) -> Dict[str, Any]:
    """List database schemas via ALL_USERS.

    Args:
        name: Optional connection name. If omitted, uses the active connection.
    """
    profile = store.get_connection(name)
    if not profile:
        return {
            "success": False,
            "error": "No Oracle connection configured. Please run 'db_save_connection' first.",
        }
    try:
        qr = oracle.list_schemas(profile)
        return {
            "success": True,
            "columns": qr.columns,
            "rows": qr.rows,
            "row_count": qr.row_count,
            "truncated": qr.truncated,
            "name": profile.name,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "name": profile.name}


def main():
    """Main entrypoint for the MCP server."""
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
