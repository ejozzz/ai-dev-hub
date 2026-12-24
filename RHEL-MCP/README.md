# RHEL MCP Server

A Model Context Protocol (MCP) server designed to securely manage, connect, and execute commands on **Red Hat Enterprise Linux (RHEL)** servers over SSH directly from your AI agent conversation.

---

## Key Highlights

- **Dynamic In-Chat Credential Management**: Provide host details and credentials directly in your chat prompt. The MCP server stores and encrypts them locally on the fly—**no editing `.env` or JSON config files, and no restarting or reloading the MCP server!**
- **Encrypted at Rest**: Sensitive data (passwords, private keys, passphrases) is encrypted using Fernet (AES-128-CBC + HMAC-SHA256) at `~/.rhel_mcp/hosts.json` with a local machine key.
- **Multi-Host Profiles**: Save multiple RHEL environments (`prod`, `staging`, `dev`, `rhel9`) and switch active targets seamlessly with `rhel_set_active_host`.
- **Instant Connection Diagnostics**: `rhel_test_connection` verifies network reachability, measures latency, and inspects the remote RHEL release (`/etc/redhat-release`), kernel version, and uptime.
- **Remote Execution**: Run commands securely on RHEL using `rhel_run_command` and inspect system metrics with `rhel_get_system_info`.

---

## Available MCP Tools

| Tool | Purpose | Key Arguments |
|------|---------|---------------|
| `rhel_save_credentials` | Save/update host credentials and optionally auto-test | `host`, `username`, `alias`, `port` (22), `password`, `key_path`, `key_data`, `set_active`, `test_now` |
| `rhel_list_hosts` | View all saved hosts (passwords masked for security) | None |
| `rhel_set_active_host` | Switch active target host for subsequent commands | `alias` |
| `rhel_remove_credentials` | Remove a saved host and disconnect its session | `alias` |
| `rhel_test_connection` | Test SSH reachability & fetch diagnostic latency/OS info | `alias` (or ad-hoc `host`, `username`, `password`, etc.) |
| `rhel_run_command` | Execute shell command on RHEL (active or chosen host) | `command`, `alias`, `timeout` |
| `rhel_get_system_info` | Get summary of OS, kernel, CPU, RAM, Disk, uptime | `alias` |
| `rhel_disconnect` | Close active SSH transport connections | `alias` (optional) |

---

## How to Talk to Your AI Agent

You can simply tell your agent in plain English:

### 1. Save and Connect to a Server
> *"Please save my RHEL server credentials: host is `192.168.1.50`, username `root`, password `MyPassword123`, alias `rhel-prod`. Test the connection immediately."*

The agent calls `rhel_save_credentials(...)` which tests the connection, reports the RHEL release version and latency, and marks `rhel-prod` as active.

### 2. Check System Health
> *"Show me the system overview and uptime for the active server."*

The agent calls `rhel_get_system_info()`.

### 3. Run Ad-Hoc Diagnostic Commands
> *"Check the status of firewalld and sshd on RHEL."*

The agent calls `rhel_run_command(command="systemctl status firewalld sshd")`.

### 4. Switch Between Multiple Servers
> *"Switch the active server to `rhel-staging`."*

The agent calls `rhel_set_active_host(alias="rhel-staging")`.

---

## Client Configuration

### Adding to Antigravity IDE / Claude Desktop

Add this configuration to your MCP settings file (e.g. `claude_desktop_config.json` or Antigravity's `mcp_config.json`):

```json
{
  "mcpServers": {
    "rhel-mcp": {
      "command": "C:\\path\\to\\RHEL-MCP\\.venv\\Scripts\\python.exe",
      "args": [
        "-m",
        "rhel_mcp.server"
      ],
      "env": {
        "PYTHONUNBUFFERED": "1"
      }
    }
  }
}
```

Or using the included helper runner:

```json
{
  "mcpServers": {
    "rhel-mcp": {
      "command": "C:\\path\\to\\RHEL-MCP\\run.bat",
      "args": []
    }
  }
}
```

---

## Local Development & Testing

### 1. Environment Setup
```bash
# Create virtual environment and install packages
uv venv --python 3.12 .venv
.venv\Scripts\activate
uv pip install -e .
```

### 2. Run Tests
```bash
.venv\Scripts\pytest -v
```

---

## Roadmap

- [x] SSH connection manager & connection pooling
- [x] In-chat dynamic encrypted credential persistence
- [x] Host switching and diagnostic testing
- [x] Command execution & system overview
- [ ] Log inspection tools (`journalctl` filtering by unit, priority, time window)
- [ ] `/var/log/*` tailing, paging, and regex search
- [ ] `/etc` config file reader, search, and diffing
