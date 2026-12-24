"""Windows Server Connector MCP Server - Entry point and tool definitions.

Remote Windows management over WinRM (pywinrm). The server has FULL CONTROL of the
remote host: inspection tools run freely, but every STATE-CHANGING tool is gated behind
a `confirm` flag. When `confirm` is falsy a mutating tool returns a
`requires_confirmation` payload WITHOUT connecting or executing anything, so the user is
always reminded before a change is made.
"""

from typing import Optional, Dict, Any
from mcp.server.mcpserver import MCPServer

from winserver_connector.credential_store import CredentialStore
from winserver_connector.winrm_client import WinRMManager
from winserver_connector.models import ConnectionProfile

# Initialize MCPServer and services
app = MCPServer("winserver-connector")
store = CredentialStore()
winrm_mgr = WinRMManager()


def _needs_confirmation(what: str) -> Dict[str, Any]:
    """Standard confirm-gate payload returned by mutating tools when confirm is falsy.

    IMPORTANT: this returns BEFORE any connection is made, so no side effect occurs.
    """
    return {
        "success": False,
        "requires_confirmation": True,
        "warning": f"This will MODIFY the remote server ({what}). Re-call with confirm=true to proceed.",
    }


def _no_profile_error() -> Dict[str, Any]:
    return {
        "success": False,
        "error": "No Windows host profile configured. Please run 'win_save_connection' first.",
    }


# ---------------------------------------------------------------------------
# Connection management (read-only, NO confirm)
# ---------------------------------------------------------------------------

@app.tool()
def win_save_connection(
    name: str,
    host: str,
    username: str,
    password: str,
    port: int = 5985,
    transport: str = "ntlm",
    use_https: bool = False,
    set_active: bool = True,
    test_now: bool = True,
) -> Dict[str, Any]:
    """Save or update WinRM credentials for a Windows server.

    Credentials are encrypted and saved to local storage (~/.winserver_connector/hosts.json).
    You do NOT need to restart the MCP server after adding or updating credentials.

    Args:
        name: Nickname/label for this host (e.g. 'prod', 'iis-web', 'default')
        host: Hostname or IP address of the Windows server
        username: Windows username (e.g. 'Administrator')
        password: Windows password
        port: WinRM port (default 5985 for http, use 5986 for https)
        transport: WinRM transport ('ntlm', 'basic', 'kerberos', 'credssp')
        use_https: Connect over HTTPS/TLS wsman (default False)
        set_active: Whether to set this host as the active target (default True)
        test_now: Immediately test the connection after saving (default True)
    """
    profile = store.save_host(
        name=name,
        host=host,
        username=username,
        password=password,
        port=port,
        transport=transport,
        use_https=use_https,
        set_active=set_active,
    )

    result = {
        "saved": True,
        "profile": profile.to_safe_dict(),
        "message": f"Successfully saved connection '{profile.name}' ({profile.username}@{profile.host}:{profile.port}).",
    }

    if test_now:
        test_res = winrm_mgr.test_connection(profile)
        store.update_test_status(profile.name, test_res.success)
        result["connection_test"] = test_res.model_dump()
        if test_res.success:
            result["message"] += (
                f" Connection test PASSED (OS: {test_res.os_name}, "
                f"PowerShell: {test_res.powershell_version}, latency: {test_res.latency_ms}ms)."
            )
        else:
            result["message"] += f" Connection test FAILED: {test_res.error}"

    return result


@app.tool()
def win_list_connections() -> Dict[str, Any]:
    """List all saved Windows host profiles.

    Displays each host's name, host/IP, port, username, transport, active status,
    and last connection status. Passwords are masked for security.
    """
    profiles = store.list_hosts()
    active_profile = store.get_host()
    return {
        "total_hosts": len(profiles),
        "active_name": active_profile.name if active_profile else None,
        "hosts": [p.to_safe_dict() for p in profiles],
    }


@app.tool()
def win_set_active_connection(name: str) -> Dict[str, Any]:
    """Set the active target Windows server by its name.

    Subsequent commands will target this host by default.

    Args:
        name: The name of the saved connection to set as active.
    """
    success = store.set_active_host(name)
    if not success:
        return {
            "success": False,
            "error": f"Connection '{name}' not found. Use 'win_list_connections' to see available hosts.",
        }
    profile = store.get_host(name)
    return {
        "success": True,
        "active_host": profile.to_safe_dict() if profile else None,
        "message": f"Active host set to '{name}' ({profile.host if profile else ''}).",
    }


@app.tool()
def win_remove_connection(name: str) -> Dict[str, Any]:
    """Remove a saved Windows host profile and drop its cached session.

    Args:
        name: The name of the connection to remove.
    """
    profile = store.get_host(name)
    if profile:
        winrm_mgr.close_for_profile(profile)

    success = store.remove_host(name)
    if not success:
        return {"success": False, "error": f"Connection '{name}' not found."}

    return {"success": True, "message": f"Connection '{name}' removed successfully."}


@app.tool()
def win_test_connection(
    name: Optional[str] = None,
    host: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    port: int = 5985,
    transport: str = "ntlm",
    use_https: bool = False,
) -> Dict[str, Any]:
    """Test WinRM connectivity to a Windows server.

    Can test either:
    1. An existing saved profile by 'name' (or the active host if all arguments are empty).
    2. An ad-hoc host without saving by providing 'host', 'username' and 'password'.

    Returns diagnostic info: OS caption, OS version, PowerShell version, hostname, latency.
    """
    if host and username:
        test_profile = ConnectionProfile(
            name=name or "temp_test",
            host=host,
            port=port,
            username=username,
            password=password,
            transport=transport,
            use_https=use_https,
        )
    else:
        test_profile = store.get_host(name)
        if not test_profile:
            return {
                "success": False,
                "error": f"No host profile found for '{name or 'active'}'. Save credentials first with 'win_save_connection'.",
            }

    res = winrm_mgr.test_connection(test_profile)
    if test_profile.name and test_profile.name != "temp_test":
        store.update_test_status(test_profile.name, res.success)

    return res.model_dump()


# ---------------------------------------------------------------------------
# Inspection (read-only, NO confirm)
# ---------------------------------------------------------------------------

def _run_readonly(name: Optional[str], script: str, timeout: int = 30) -> Dict[str, Any]:
    """Shared helper for read-only inspection tools."""
    profile = store.get_host(name)
    if not profile:
        return _no_profile_error()
    res = winrm_mgr.run_ps(profile, script, timeout=timeout)
    return {
        "success": res.status_code == 0,
        "status_code": res.status_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "duration_ms": res.duration_ms,
        "name": res.name,
        "host": res.host,
    }


@app.tool()
def win_system_info(name: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve a system diagnostic overview of the Windows server.

    Fetches OS caption/version, hostname, CPU, RAM, disk usage, and uptime via
    Get-CimInstance / Get-Counter.

    Args:
        name: Optional connection name. If omitted, uses the active host.
    """
    script = r"""
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$uptime = (Get-Date) - $os.LastBootUpTime
$disks = Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
    "{0} {1:N1}GB free / {2:N1}GB total" -f $_.DeviceID, ($_.FreeSpace/1GB), ($_.Size/1GB)
}
Write-Output "===OS==="
Write-Output $os.Caption
Write-Output "===OS_VERSION==="
Write-Output $os.Version
Write-Output "===HOSTNAME==="
Write-Output $env:COMPUTERNAME
Write-Output "===CPU==="
Write-Output ("{0} ({1} logical cores)" -f $cpu.Name, $cs.NumberOfLogicalProcessors)
Write-Output "===RAM==="
Write-Output ("{0:N1}GB free / {1:N1}GB total" -f ($os.FreePhysicalMemory/1MB), ($cs.TotalPhysicalMemory/1GB))
Write-Output "===DISK==="
$disks | ForEach-Object { Write-Output $_ }
Write-Output "===UPTIME==="
Write-Output ("{0}d {1}h {2}m" -f $uptime.Days, $uptime.Hours, $uptime.Minutes)
"""
    return _run_readonly(name, script)


@app.tool()
def win_iis_sites(name: Optional[str] = None) -> Dict[str, Any]:
    """List IIS websites and application pools on the Windows server.

    Uses the WebAdministration module (Get-Website, Get-WebAppPoolState). If the module
    is not available (IIS management tools not installed), falls back to
    'appcmd.exe list sites'.

    Args:
        name: Optional connection name. If omitted, uses the active host.
    """
    script = r"""
if (Get-Module -ListAvailable -Name WebAdministration) {
    Import-Module WebAdministration -ErrorAction SilentlyContinue
    Write-Output "===SITES==="
    Get-Website | ForEach-Object {
        Write-Output ("{0}`t{1}`t{2}" -f $_.Name, $_.State, $_.applicationPool)
    }
    Write-Output "===APPPOOLS==="
    Get-ChildItem IIS:\AppPools | ForEach-Object {
        $state = (Get-WebAppPoolState -Name $_.Name).Value
        Write-Output ("{0}`t{1}" -f $_.Name, $state)
    }
} else {
    Write-Output "===SITES (appcmd fallback)==="
    & "$env:windir\system32\inetsrv\appcmd.exe" list sites
    Write-Output "===APPPOOLS (appcmd fallback)==="
    & "$env:windir\system32\inetsrv\appcmd.exe" list apppools
}
"""
    return _run_readonly(name, script)


@app.tool()
def win_iis_site_status(site: str, name: Optional[str] = None, probe_url: Optional[str] = None) -> Dict[str, Any]:
    """Report the state and bindings of a single IIS site, optionally probing it over HTTP.

    Args:
        site: The IIS site name.
        name: Optional connection name. If omitted, uses the active host.
        probe_url: Optional URL to probe with Invoke-WebRequest; reports the HTTP status code.
    """
    safe_site = site.replace("'", "''")
    probe_block = ""
    if probe_url:
        safe_url = probe_url.replace("'", "''")
        probe_block = (
            "Write-Output \"===PROBE===\"\n"
            "try {\n"
            f"    $resp = Invoke-WebRequest -UseBasicParsing -Uri '{safe_url}' -TimeoutSec 15\n"
            "    Write-Output (\"StatusCode={0}\" -f $resp.StatusCode)\n"
            "} catch {\n"
            "    Write-Output (\"ProbeError={0}\" -f $_.Exception.Message)\n"
            "}\n"
        )
    script = (
        "Import-Module WebAdministration -ErrorAction SilentlyContinue\n"
        f"$s = Get-Website -Name '{safe_site}'\n"
        "if ($null -eq $s) { Write-Output \"SiteNotFound\"; exit 1 }\n"
        "Write-Output \"===STATE===\"\n"
        "Write-Output $s.State\n"
        "Write-Output \"===BINDINGS===\"\n"
        f"Get-WebBinding -Name '{safe_site}' | ForEach-Object {{ Write-Output $_.bindingInformation }}\n"
        + probe_block
    )
    return _run_readonly(name, script)


@app.tool()
def win_event_log(
    log_name: str = "Application",
    level: Optional[int] = None,
    count: int = 50,
    since: Optional[str] = None,
    name: Optional[str] = None,
) -> Dict[str, Any]:
    """Read entries from a Windows event log via Get-WinEvent.

    Args:
        log_name: Event log name (e.g. 'Application', 'System', 'Security'). Default 'Application'.
        level: Optional severity level filter (1=Critical, 2=Error, 3=Warning, 4=Information).
        count: Maximum number of events to return (default 50).
        since: Optional ISO-8601 start time (e.g. '2024-01-01T00:00:00'); only newer events.
        name: Optional connection name. If omitted, uses the active host.
    """
    safe_log = log_name.replace("'", "''")
    filters = [f"LogName='{safe_log}'"]
    if level is not None:
        filters.append(f"Level={int(level)}")
    if since:
        safe_since = since.replace("'", "''")
        filters.append(f"StartTime='{safe_since}'")
    filter_hash = "; ".join(filters)
    count_i = max(1, int(count))
    script = (
        f"$ErrorActionPreference='Stop'\n"
        f"try {{\n"
        f"  Get-WinEvent -FilterHashtable @{{{filter_hash}}} -MaxEvents {count_i} | ForEach-Object {{\n"
        "    Write-Output (\"{0}`t{1}`t{2}`t{3}`t{4}\" -f $_.TimeCreated, $_.LevelDisplayName, $_.Id, $_.ProviderName, ($_.Message -replace \"`r`n\", ' '))\n"
        "  }\n"
        "} catch {\n"
        "  Write-Output (\"EventLogError={0}\" -f $_.Exception.Message)\n"
        "}\n"
    )
    return _run_readonly(name, script)


@app.tool()
def win_service_status(service: Optional[str] = None, name: Optional[str] = None) -> Dict[str, Any]:
    """Report the status of Windows services via Get-Service.

    Args:
        service: Optional service name to filter; omit to list all services.
        name: Optional connection name. If omitted, uses the active host.
    """
    if service:
        safe_service = service.replace("'", "''")
        script = (
            f"Get-Service -Name '{safe_service}' | ForEach-Object {{\n"
            "  Write-Output (\"{0}`t{1}`t{2}\" -f $_.Name, $_.Status, $_.DisplayName)\n"
            "}\n"
        )
    else:
        script = (
            "Get-Service | ForEach-Object {\n"
            "  Write-Output (\"{0}`t{1}`t{2}\" -f $_.Name, $_.Status, $_.DisplayName)\n"
            "}\n"
        )
    return _run_readonly(name, script)


@app.tool()
def win_read_log(path: str, tail: int = 200, name: Optional[str] = None) -> Dict[str, Any]:
    """Read the tail of a remote log file via Get-Content -Tail (capped).

    Args:
        path: Absolute path to the log file on the remote host.
        tail: Number of trailing lines to return (default 200, capped at 2000).
        name: Optional connection name. If omitted, uses the active host.
    """
    tail_i = max(1, min(int(tail), 2000))
    safe_path = path.replace("'", "''")
    script = (
        f"if (-not (Test-Path -LiteralPath '{safe_path}')) {{ Write-Output 'FileNotFound'; exit 1 }}\n"
        f"Get-Content -LiteralPath '{safe_path}' -Tail {tail_i}\n"
    )
    return _run_readonly(name, script)


# ---------------------------------------------------------------------------
# State-changing tools (REQUIRE confirm gate)
# ---------------------------------------------------------------------------

def _run_mutating(name: Optional[str], script: str, timeout: int = 60) -> Dict[str, Any]:
    """Shared helper that actually connects and runs a mutating script (confirm already checked)."""
    profile = store.get_host(name)
    if not profile:
        return _no_profile_error()
    res = winrm_mgr.run_ps(profile, script, timeout=timeout)
    return {
        "success": res.status_code == 0,
        "status_code": res.status_code,
        "stdout": res.stdout,
        "stderr": res.stderr,
        "duration_ms": res.duration_ms,
        "name": res.name,
        "host": res.host,
    }


@app.tool()
def win_run_powershell(
    script: str,
    confirm: bool = False,
    name: Optional[str] = None,
    timeout: int = 60,
) -> Dict[str, Any]:
    """Execute an arbitrary PowerShell script on the remote Windows server.

    STATE-CHANGING: this can modify the remote server. When `confirm` is False (default)
    this does NOT connect or execute; it returns a requires_confirmation payload. Re-call
    with confirm=true to actually run the script.

    Args:
        script: The PowerShell script to execute.
        confirm: Must be True to actually run. Default False (confirmation gate).
        name: Optional connection name. If omitted, uses the active host.
        timeout: Maximum execution timeout in seconds (default 60).
    """
    if not confirm:
        return _needs_confirmation("runs arbitrary PowerShell")
    return _run_mutating(name, script, timeout=timeout)


@app.tool()
def win_restart_service(service: str, confirm: bool = False, name: Optional[str] = None) -> Dict[str, Any]:
    """Restart a Windows service.

    STATE-CHANGING: when `confirm` is False (default) this does NOT connect or execute;
    it returns a requires_confirmation payload. Re-call with confirm=true to proceed.

    Args:
        service: The service name to restart.
        confirm: Must be True to actually restart. Default False (confirmation gate).
        name: Optional connection name. If omitted, uses the active host.
    """
    if not confirm:
        return _needs_confirmation(f"restarts service '{service}'")
    safe_service = service.replace("'", "''")
    script = f"Restart-Service -Name '{safe_service}' -Force -ErrorAction Stop; Get-Service -Name '{safe_service}' | ForEach-Object {{ Write-Output $_.Status }}"
    return _run_mutating(name, script)


@app.tool()
def win_set_service(
    service: str,
    action: str = "restart",
    confirm: bool = False,
    name: Optional[str] = None,
) -> Dict[str, Any]:
    """Start, stop, or restart a Windows service.

    STATE-CHANGING: when `confirm` is False (default) this does NOT connect or execute;
    it returns a requires_confirmation payload. Re-call with confirm=true to proceed.

    Args:
        service: The service name.
        action: One of 'start', 'stop', 'restart'. Default 'restart'.
        confirm: Must be True to actually act. Default False (confirmation gate).
        name: Optional connection name. If omitted, uses the active host.
    """
    if not confirm:
        return _needs_confirmation(f"{action}s service '{service}'")
    action_l = (action or "restart").lower()
    safe_service = service.replace("'", "''")
    cmd_map = {
        "start": f"Start-Service -Name '{safe_service}' -ErrorAction Stop",
        "stop": f"Stop-Service -Name '{safe_service}' -Force -ErrorAction Stop",
        "restart": f"Restart-Service -Name '{safe_service}' -Force -ErrorAction Stop",
    }
    if action_l not in cmd_map:
        return {"success": False, "error": f"Invalid action '{action}'. Use start, stop, or restart."}
    script = f"{cmd_map[action_l]}; Get-Service -Name '{safe_service}' | ForEach-Object {{ Write-Output $_.Status }}"
    return _run_mutating(name, script)


@app.tool()
def win_recycle_app_pool(pool: str, confirm: bool = False, name: Optional[str] = None) -> Dict[str, Any]:
    """Recycle an IIS application pool.

    STATE-CHANGING: when `confirm` is False (default) this does NOT connect or execute;
    it returns a requires_confirmation payload. Re-call with confirm=true to proceed.

    Args:
        pool: The application pool name.
        confirm: Must be True to actually recycle. Default False (confirmation gate).
        name: Optional connection name. If omitted, uses the active host.
    """
    if not confirm:
        return _needs_confirmation(f"recycles app pool '{pool}'")
    safe_pool = pool.replace("'", "''")
    script = (
        "Import-Module WebAdministration -ErrorAction Stop\n"
        f"Restart-WebAppPool -Name '{safe_pool}'\n"
        f"Write-Output (Get-WebAppPoolState -Name '{safe_pool}').Value\n"
    )
    return _run_mutating(name, script)


@app.tool()
def win_set_app_pool(
    pool: str,
    action: str = "recycle",
    confirm: bool = False,
    name: Optional[str] = None,
) -> Dict[str, Any]:
    """Start, stop, or recycle an IIS application pool.

    STATE-CHANGING: when `confirm` is False (default) this does NOT connect or execute;
    it returns a requires_confirmation payload. Re-call with confirm=true to proceed.

    Args:
        pool: The application pool name.
        action: One of 'start', 'stop', 'recycle'. Default 'recycle'.
        confirm: Must be True to actually act. Default False (confirmation gate).
        name: Optional connection name. If omitted, uses the active host.
    """
    if not confirm:
        return _needs_confirmation(f"{action}s app pool '{pool}'")
    action_l = (action or "recycle").lower()
    safe_pool = pool.replace("'", "''")
    cmd_map = {
        "start": f"Start-WebAppPool -Name '{safe_pool}'",
        "stop": f"Stop-WebAppPool -Name '{safe_pool}'",
        "recycle": f"Restart-WebAppPool -Name '{safe_pool}'",
    }
    if action_l not in cmd_map:
        return {"success": False, "error": f"Invalid action '{action}'. Use start, stop, or recycle."}
    script = (
        "Import-Module WebAdministration -ErrorAction Stop\n"
        f"{cmd_map[action_l]}\n"
        f"Write-Output (Get-WebAppPoolState -Name '{safe_pool}').Value\n"
    )
    return _run_mutating(name, script)


@app.tool()
def win_restart_iis_site(
    site: str,
    action: str = "restart",
    confirm: bool = False,
    name: Optional[str] = None,
) -> Dict[str, Any]:
    """Start, stop, or restart an IIS website.

    STATE-CHANGING: when `confirm` is False (default) this does NOT connect or execute;
    it returns a requires_confirmation payload. Re-call with confirm=true to proceed.

    Args:
        site: The IIS site name.
        action: One of 'start', 'stop', 'restart'. Default 'restart'.
        confirm: Must be True to actually act. Default False (confirmation gate).
        name: Optional connection name. If omitted, uses the active host.
    """
    if not confirm:
        return _needs_confirmation(f"{action}s IIS site '{site}'")
    action_l = (action or "restart").lower()
    safe_site = site.replace("'", "''")
    if action_l == "start":
        body = f"Start-Website -Name '{safe_site}'"
    elif action_l == "stop":
        body = f"Stop-Website -Name '{safe_site}'"
    elif action_l == "restart":
        body = f"Stop-Website -Name '{safe_site}'; Start-Website -Name '{safe_site}'"
    else:
        return {"success": False, "error": f"Invalid action '{action}'. Use start, stop, or restart."}
    script = (
        "Import-Module WebAdministration -ErrorAction Stop\n"
        f"{body}\n"
        f"Write-Output (Get-Website -Name '{safe_site}').State\n"
    )
    return _run_mutating(name, script)


@app.tool()
def win_disconnect(name: Optional[str] = None) -> Dict[str, Any]:
    """Drop cached WinRM session(s).

    Args:
        name: Specific connection name to drop, or omit to drop all cached sessions.
    """
    if name:
        profile = store.get_host(name)
        if profile:
            winrm_mgr.close_for_profile(profile)
            return {"success": True, "message": f"Closed session for '{name}'."}
        return {"success": False, "error": f"Connection '{name}' not found."}
    winrm_mgr.close_all()
    return {"success": True, "message": "Closed all cached WinRM sessions."}


def main():
    """Main entrypoint for the MCP server."""
    app.run(transport="stdio")


if __name__ == "__main__":
    main()
