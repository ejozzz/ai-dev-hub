"""RHEL MCP Server - Entry point and tool definitions."""

import sys
from typing import Optional, Dict, Any
from mcp.server.mcpserver import MCPServer

from rhel_mcp.credential_store import CredentialStore
from rhel_mcp.ssh_client import SSHManager
from rhel_mcp.models import HostProfile

# Initialize MCPServer and services
app = MCPServer("rhel-mcp")
store = CredentialStore()
ssh_manager = SSHManager()


@app.tool()
def rhel_save_credentials(
    host: str,
    username: str,
    alias: str = "default",
    port: int = 22,
    password: Optional[str] = None,
    key_path: Optional[str] = None,
    key_data: Optional[str] = None,
    passphrase: Optional[str] = None,
    set_active: bool = True,
    test_now: bool = True,
) -> Dict[str, Any]:
    """Save or update SSH credentials for a RHEL server.

    Credentials are automatically encrypted and saved to local storage (~/.rhel_mcp/hosts.json).
    You do NOT need to restart the MCP server after adding or updating credentials.

    Args:
        host: Hostname or IP address of the RHEL server
        username: SSH username (e.g., 'root', 'ec2-user')
        alias: Nickname/label for this host (e.g. 'prod', 'rhel9', 'default')
        port: SSH port (default is 22)
        password: SSH password (optional if using key)
        key_path: Local filesystem path to private key (e.g., '~/.ssh/id_rsa')
        key_data: Raw private key string (PEM / OpenSSH format)
        passphrase: Passphrase for the private key if it is passphrase-protected
        set_active: Whether to set this host as the active target (default True)
        test_now: Immediately test the SSH connection after saving (default True)
    """
    profile = store.save_host(
        alias=alias,
        host=host,
        username=username,
        port=port,
        password=password,
        key_path=key_path,
        key_data=key_data,
        passphrase=passphrase,
        set_active=set_active,
    )

    result = {
        "saved": True,
        "profile": profile.to_safe_dict(),
        "message": f"Successfully saved credentials for host '{profile.alias}' ({profile.username}@{profile.host}:{profile.port})."
    }

    if test_now:
        test_res = ssh_manager.test_connection(profile)
        store.update_test_status(profile.alias, test_res.success)
        result["connection_test"] = test_res.model_dump()
        if test_res.success:
            result["message"] += f" Connection test PASSED (OS: {test_res.os_release}, latency: {test_res.latency_ms}ms)."
        else:
            result["message"] += f" Connection test FAILED: {test_res.error}"

    return result


@app.tool()
def rhel_list_hosts() -> Dict[str, Any]:
    """List all saved RHEL host profiles.

    Displays each host's alias, IP/hostname, port, username, active status,
    and last connection status. Passwords and private keys are masked for security.
    """
    profiles = store.list_hosts()
    active_profile = store.get_host()
    return {
        "total_hosts": len(profiles),
        "active_alias": active_profile.alias if active_profile else None,
        "hosts": [p.to_safe_dict() for p in profiles],
    }


@app.tool()
def rhel_set_active_host(alias: str) -> Dict[str, Any]:
    """Set the active target RHEL server by its alias.

    Subsequent commands will target this host by default.

    Args:
        alias: The alias of the saved host to set as active.
    """
    success = store.set_active_host(alias)
    if not success:
        return {
            "success": False,
            "error": f"Host with alias '{alias}' not found. Use 'rhel_list_hosts' to see available hosts."
        }
    profile = store.get_host(alias)
    return {
        "success": True,
        "active_host": profile.to_safe_dict() if profile else None,
        "message": f"Active host set to '{alias}' ({profile.host if profile else ''})."
    }


@app.tool()
def rhel_remove_credentials(alias: str) -> Dict[str, Any]:
    """Remove a saved RHEL host profile and disconnect its active session.

    Args:
        alias: The alias of the host to remove.
    """
    profile = store.get_host(alias)
    if profile:
        ssh_manager.close_for_profile(profile)

    success = store.remove_host(alias)
    if not success:
        return {"success": False, "error": f"Host '{alias}' not found."}

    return {"success": True, "message": f"Host '{alias}' removed successfully."}


@app.tool()
def rhel_test_connection(
    alias: Optional[str] = None,
    host: Optional[str] = None,
    username: Optional[str] = None,
    port: int = 22,
    password: Optional[str] = None,
    key_path: Optional[str] = None,
    key_data: Optional[str] = None,
    passphrase: Optional[str] = None,
) -> Dict[str, Any]:
    """Test SSH connectivity to a RHEL server.

    Can test either:
    1. An existing saved profile by 'alias' (or active host if all arguments are empty).
    2. An ad-hoc host without saving by providing 'host' and 'username' (+ 'password' or 'key_path'/'key_data').

    Returns diagnostic info: OS release, kernel version, hostname, uptime, latency.
    """
    if host and username:
        # Ad-hoc test profile
        test_profile = HostProfile(
            alias=alias or "temp_test",
            host=host,
            port=port,
            username=username,
            password=password,
            key_path=key_path,
            key_data=key_data,
            passphrase=passphrase,
        )
    else:
        # Use saved profile
        test_profile = store.get_host(alias)
        if not test_profile:
            return {
                "success": False,
                "error": f"No host profile found for alias '{alias or 'active'}'. Save credentials first with 'rhel_save_credentials'."
            }

    res = ssh_manager.test_connection(test_profile)
    if test_profile.alias and test_profile.alias != "temp_test":
        store.update_test_status(test_profile.alias, res.success)

    return res.model_dump()


@app.tool()
def rhel_run_command(
    command: str,
    alias: Optional[str] = None,
    timeout: int = 60,
) -> Dict[str, Any]:
    """Execute a shell command on the remote RHEL server via SSH.

    Args:
        command: The shell command to execute on RHEL (e.g., 'uname -a', 'systemctl status sshd', 'cat /etc/redhat-release')
        alias: Optional host alias. If not specified, runs on the active host.
        timeout: Maximum execution timeout in seconds (default 60s).
    """
    profile = store.get_host(alias)
    if not profile:
        return {
            "success": False,
            "error": "No RHEL host profile configured. Please run 'rhel_save_credentials' first."
        }

    try:
        cmd_result = ssh_manager.run_command(profile, command, timeout=timeout)
        return {
            "success": cmd_result.exit_code == 0,
            "command": cmd_result.command,
            "exit_code": cmd_result.exit_code,
            "stdout": cmd_result.stdout,
            "stderr": cmd_result.stderr,
            "duration_ms": cmd_result.duration_ms,
            "host": cmd_result.host,
            "alias": cmd_result.alias,
        }
    except Exception as e:
        return {
            "success": False,
            "command": command,
            "error": str(e),
            "host": profile.host,
            "alias": profile.alias,
        }


@app.tool()
def rhel_get_system_info(alias: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve comprehensive system diagnostic overview of the RHEL server.

    Fetches:
    - RHEL Release & Kernel
    - Hostname & Architecture
    - CPU info & Load average
    - Memory usage (RAM & Swap)
    - Root disk usage
    - System uptime
    """
    profile = store.get_host(alias)
    if not profile:
        return {
            "success": False,
            "error": "No RHEL host profile configured. Please run 'rhel_save_credentials' first."
        }

    try:
        script = """
        echo "===OS===" && (cat /etc/redhat-release 2>/dev/null || cat /etc/os-release | grep PRETTY_NAME | cut -d= -f2 | tr -d '"')
        echo "===KERNEL===" && uname -r
        echo "===ARCH===" && uname -m
        echo "===UPTIME===" && uptime
        echo "===LOAD===" && cat /proc/loadavg
        echo "===MEMORY===" && free -h
        echo "===DISK===" && df -h /
        """
        res = ssh_manager.run_command(profile, script, timeout=15)
        if res.exit_code != 0:
            return {"success": False, "error": res.stderr}

        sections = {}
        curr_key = "GENERAL"
        lines = res.stdout.splitlines()
        for line in lines:
            if line.startswith("===") and line.endswith("==="):
                curr_key = line.strip("=").lower()
                sections[curr_key] = []
            else:
                sections.setdefault(curr_key, []).append(line)

        formatted = {k: "\n".join(v).strip() for k, v in sections.items()}
        return {
            "success": True,
            "alias": profile.alias,
            "host": profile.host,
            "info": formatted,
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "host": profile.host,
        }


@app.tool()
def rhel_disconnect(alias: Optional[str] = None) -> Dict[str, Any]:
    """Disconnect active SSH connection(s).

    Args:
        alias: Specific host alias to disconnect, or omit to disconnect all active sessions.
    """
    if alias:
        profile = store.get_host(alias)
        if profile:
            ssh_manager.close_for_profile(profile)
            return {"success": True, "message": f"Closed connection for '{alias}'."}
        return {"success": False, "error": f"Host '{alias}' not found."}
    else:
        ssh_manager.close_all()
        return {"success": True, "message": "Closed all active SSH connections."}


def main():
    """Main entrypoint for the MCP server."""
    # Stdio transport for standard MCP clients
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
