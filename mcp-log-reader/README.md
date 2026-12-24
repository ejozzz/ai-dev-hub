# MCP Log Reader (`mcp-log-reader`)

High-performance production incident log and multi-zip analyzer MCP server. Built for rapid investigation of massive, nested production log archives on local Windows workstations.

## 🚀 Key Features

* **Parallel Multi-Zip Ingestion**: Handles drops with ~24 `.zip` files and loose `.log` files in parallel across all CPU cores.
* **Recursive Decompression**: Automatically unpacks nested `.log.gz` and inner `.zip` files so all rotated logs are uncompressed and directly searchable.
* **Incident Cache Management**: Caches uncompressed logs in `%LOCALAPPDATA%\AIIncidentCache\` (safe from Windows Defender scanning friction) with automatic LRU cleanup.
* **Native Ripgrep Acceleration**: Uses compiled `rg.exe` for sub-100ms multi-gigabyte searches across all server nodes.
* **Multi-line Stack Trace Grouping**: Groups entire exceptions from timestamp to timestamp, extracting error signatures (`ExceptionClass + TopFrame`) with occurrence counts.
* **Token-Safe Payloads**: Never dumps raw megabytes over JSON-RPC. Returns clean, token-bounded summaries and exact context windows.

---

## 🛠️ MCP Tools

| Tool | Description |
| :--- | :--- |
| `open_incident_bundle(path, force_reindex=False)` | Ingests an incident folder (with loose logs or multiple zips) into high-speed cache. Returns Bundle ID. |
| `triage_errors(bundle_id, limit=20)` | Summarizes all unique exceptions and error signatures across all nodes with counts. |
| `get_error_details(bundle_id, signature_id, context_lines=15)` | Fetches the full intact multi-line stack trace and surrounding context for a specific error. |
| `search_trace(bundle_id, query, is_regex=False, limit=30)` | Ultra-fast Ripgrep search for session IDs, transaction IDs, or keywords. |
| `get_incident_window(bundle_id, target_time, span_minutes=5)` | Slices logs across all nodes surrounding a specific incident timestamp. |
| `tail_log(bundle_id, relative_file, lines=100)` | Instant reverse-seek tail of a specific log file in the bundle. |
| `list_bundle_files(bundle_id)` | Lists all uncompressed files, line counts, sizes, and detected cluster nodes. |

---

## 🧪 Testing

Run unit tests:
```bash
python -m pytest tests/test_log_reader.py -v
```

Run interactive demo:
```bash
python demo.py
```

---

## 🔌 IDE Integration (Claude Desktop, Cursor, Antigravity)

Add to your MCP configuration file (`claude_desktop_config.json` or `.gemini/config`):

```json
{
  "mcpServers": {
    "mcp-log-reader": {
      "command": "python",
      "args": ["-m", "mcp_log_reader.server"],
      "cwd": "/path/to/ai-mcp-assistant/mcp-log-reader"
    }
  }
}
```
