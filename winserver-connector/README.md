# Windows Server Connector MCP Server

A Model Context Protocol (MCP) server for securely managing, inspecting, and controlling
remote **Windows Server** hosts over **WinRM** (using `pywinrm`) directly from your AI
agent conversation.

---

## ⚠️ FULL CONTROL — read this first

This server has **FULL CONTROL** of the remote host, not read-only access. Inspection
tools run freely, but **every state-changing tool is gated behind a `confirm` flag**:

- When you call a mutating tool with `confirm=False` (the default), the server **does NOT
  connect or execute anything**. It returns:

  ```json
  {
    "success": false,
    "requires_confirmation": true,
    "warning": "This will MODIFY the remote server (<what it will change>). Re-call with confirm=true to proceed."
  }
  ```

- Only when you re-call with `confirm=true` does the server connect and perform the change.

This is a deliberate "remind the user before executing" safeguard. The mutating tools are:
`win_run_powershell`, `win_restart_service`, `win_set_service`, `win_recycle_app_pool`,
`win_set_app_pool`, and `win_restart_iis_site`.

---

## Key Highlights

- **Dynamic In-Chat Credential Management**: Provide host details and credentials in chat.
  The server encrypts and stores them locally — no editing config files, no restart.
- **Encrypted at Rest**: Passwords are encrypted using Fernet (AES-128-CBC + HMAC-SHA256)
  at `~/.winserver_connector/hosts.json` with a local machine key (`.secret.key`).
- **Multi-Host Profiles**: Save multiple Windows environments and switch active targets
  by name with `win_set_active_connection`.
- **Inspection**: System overview, IIS sites/app pools, IIS site status with optional HTTP
  probe, Windows event logs, service status, and remote log-file tailing.
- **Controlled Changes**: Arbitrary PowerShell, service start/stop/restart, app-pool
  start/stop/recycle, and IIS site start/stop/restart — all behind the confirm gate.

---

## Enabling WinRM on the target Windows server

On the **remote** Windows host, enable PowerShell remoting (run as Administrator):

```powershell
Enable-PSRemoting -Force
```

For a **workgroup** (non-domain) host, or when connecting by IP, configure trusted hosts
and authentication on the client (or appropriate settings on the server):

```powershell
# On the CLIENT machine (where this connector runs):
Set-Item WSMan:\localhost\Client\TrustedHosts -Value "192.168.1.50" -Force

# Allow Basic auth / unencrypted only if NOT using HTTPS (lab use):
Set-Item WSMan:\localhost\Client\Service\Auth\Basic $true
```

Notes on transports:

- **`ntlm`** (default): works for local accounts and domain accounts; recommended for
  workgroup hosts. No extra client config needed beyond TrustedHosts.
- **`basic`**: simplest, but sends credentials base64-encoded; only use over **HTTPS**
  (`use_https=True`, port `5986`) or in a trusted lab.
- **`kerberos`** / **`credssp`**: domain scenarios / credential delegation.

Default endpoint is `http://<host>:5985/wsman`. With `use_https=True` it becomes
`https://<host>:5986/wsman` and the server certificate is **not** validated
(`server_cert_validation="ignore"`), so TLS provides encryption but not host identity.

---

## Available MCP Tools

### Connection management (read-only, no confirm)

| Tool | Purpose |
|------|---------|
| `win_save_connection` | Save/update encrypted credentials, optionally auto-test |
| `win_list_connections` | List all saved hosts (passwords masked) |
| `win_set_active_connection` | Switch the active target host by name |
| `win_remove_connection` | Remove a saved host and drop its session |
| `win_test_connection` | Test WinRM reachability; reports OS caption, PowerShell version, latency |

### Inspection (read-only, no confirm)

| Tool | Purpose |
|------|---------|
| `win_system_info` | OS, hostname, CPU, RAM, disk, uptime |
| `win_iis_sites` | List IIS websites and app pools (appcmd fallback if WebAdministration missing) |
| `win_iis_site_status` | A single site's state + bindings, optional HTTP probe |
| `win_event_log` | Read event log entries via Get-WinEvent (filter by level, count, since) |
| `win_service_status` | Report Windows service status via Get-Service |
| `win_read_log` | Tail a remote log file via Get-Content -Tail |

### State-changing (REQUIRE `confirm=true`)

| Tool | Purpose |
|------|---------|
| `win_run_powershell` | Run an arbitrary PowerShell script |
| `win_restart_service` | Restart a service |
| `win_set_service` | Start / stop / restart a service |
| `win_recycle_app_pool` | Recycle an IIS app pool |
| `win_set_app_pool` | Start / stop / recycle an IIS app pool |
| `win_restart_iis_site` | Start / stop / restart an IIS website |
| `win_disconnect` | Drop cached WinRM session(s) |

---

## Local Development & Testing

```bash
# Create virtual environment and install
python -m venv .venv
.venv\Scripts\activate
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m pip install pytest

# Run tests (no live Windows server required)
.venv\Scripts\python.exe -m pytest -q
```

The test suite verifies the confirm gate (no connection attempted when `confirm` is
omitted/false), the credential store round-trip (password encrypted at rest, `is_active`
promotion), and importability from any working directory.
