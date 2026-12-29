# AI Dev Hub

> **A Local-First Desktop Workbench & Model Context Protocol (MCP) Ecosystem**

`ai-dev-hub` is a desktop management cockpit and integrated suite of local Model Context Protocol (MCP) servers designed to give AI coding agents (Claude, Antigravity, Cursor, Kiro, Qoder, Copilot) deep codebase, memory, database, log, Linux, and Windows Server capabilities.

---

## Ecosystem Architecture

```mermaid
flowchart TD
    subgraph Cockpit ["Desktop Cockpit"]
        Hub["AI Dev Hub (Tauri v2 + React 18)"]
    end

    subgraph Agents ["AI Agent Environment"]
        Agent["Antigravity / Claude / Cursor / Kiro / Qoder"]
    end

    subgraph Intelligence ["Memory & Code Intelligence"]
        Mem["mcp-memory\n(Facts, Styles, Personas, SQLite)"]
        Code["code-context\n(Tree-sitter, Hybrid AST, Vectors)"]
    end

    subgraph Infrastructure ["Infrastructure & Telemetry Connectors"]
        Log["mcp-log-reader\n(Fast Zip & Log Analyzer)"]
        RHEL["RHEL-MCP\n(Linux / SSH System Inspector)"]
        Win["winserver-connector\n(WinRM / Windows Server)"]
        DB["db-connector\n(Read-only Oracle & MongoDB Inspection)"]
    end

    Hub -.->|Supervises & Configures| Mem
    Hub -.->|Supervises & Configures| Code
    Hub -.->|Supervises & Configures| Log
    Hub -.->|Supervises & Configures| RHEL
    Hub -.->|Supervises & Configures| Win
    Hub -.->|Supervises & Configures| DB

    Agent <===>|stdio JSON-RPC| Mem
    Agent <===>|stdio JSON-RPC| Code
    Agent <===>|stdio JSON-RPC| Log
    Agent <===>|stdio JSON-RPC| RHEL
    Agent <===>|stdio JSON-RPC| Win
    Agent <===>|stdio JSON-RPC| DB
```

---

## What's Inside

### 1. `ai-dev-hub` — Desktop Management Cockpit
A local desktop workbench (`v0.11.0`) built with **Tauri v2**, **React 18**, and **Tailwind CSS v4** (Graphite Workbench UI):
* Supervises all 6 background MCP engines with inline Start / Stop / Restart controls and a `Ctrl+K` command palette.
* Built-in workbenches: Hub Engine repo index & incremental refresh, Oracle **SQL IDE** (formatter, highlighting, autocomplete) & MongoDB **Visual Filter/Search Bar + JSON editor**, MobaXterm-style **RHEL SSH** terminal & folder browser with Smart Guard, **Windows Server** manager with 1-click native **RDP** (`mstsc.exe`), human-readable **Memory** viewer, **Log Reader**, and **GitLab Release Audit**.
* Generates copy-paste IDE MCP configuration snippets for Kiro, Claude Code, Qoder, and VS Code.
* Double-click `ai-dev-hub/run-dev.bat` on Windows to launch in dev mode (automatically loads VS 2022 MSVC). See [`ai-dev-hub/README.md`](ai-dev-hub/README.md) for full details.

### 2. `mcp-memory` — Long-Term Agent Memory & Fact Storage
Private, local persistent memory for coding agents:
* **Evidence-Based Facts**: Saves verified project facts, architecture notes, and test commands into local SQLite databases.
* **Agent Personas**: Registers and manages specialized agent personas.
* **Style Learning**: Automatically tracks and enforces user code preferences, architectural rules, and design constraints across sessions.
* **Zero Cloud Dependency**: 100% private to the workstation.

### 3. `mcp-log-reader` — Incident Log & Zip Archive Analyzer
High-performance incident log and multi-zip archive analyzer:
* Built for rapid triage of massive, nested production log archives without manual decompression.
* Streams large multi-gigabyte log files with index-based seek and regex filtering (bundled with `rg.exe`).
* Automatically detects stack traces, error clusters, and timestamp anomalies.

### 4. `RHEL-MCP` — Enterprise Linux Management Server
Secure Model Context Protocol server for managing Red Hat Enterprise Linux environments:
* Connects securely over SSH using identity key authentication.
* Inspects systemd services, CPU/memory pressure, journalctl logs, and kernel metrics.
* Sandboxed command execution with guardrails against destructive operations.

### 5. `code-context` — Deep Codebase Intelligence Server
Local code intelligence and semantic graph engine:
* **Tree-Sitter AST & Specialized Parsers**: Supports Python, JavaScript/TypeScript, Java, C#, Go, Rust, Kotlin, PHP, Ruby, C/C++, Dart, SQL, UI views/templates, and docs — extracts symbols, functions, classes, and cross-file call edges.
* **Hybrid Search Engine**: Combines SQLite FTS5 lexical search with vector embeddings.
* **Graph Analysis**: NetworkX-powered dependency tracing for callers, callees, and change impact prediction.

### 6. `db-connector` — Read-Only Database Introspection
Gives AI agents safe, read-only introspection of target **Oracle** and **MongoDB** databases:
* Encrypted connection profiles (Fernet-encrypted passwords and MongoDB URIs), with masked summaries.
* Schema & collection discovery: Oracle tables/columns (`ALL_TABLES` / `ALL_TAB_COLUMNS`) and MongoDB databases/collections with inferred field sampling.
* Guarded read-only execution: Oracle `SELECT`/`WITH` queries and MongoDB `find`/`aggregate`/`count`/`distinct` JSON descriptors (recursively blocking `$out`, `$merge`, `$where`, `$function`, `$accumulator`).

### 7. `winserver-connector` — Windows Server Automation
Remote Windows host inspector and management server:
* Connects over WinRM using `pywinrm`.
* Queries Windows Event Viewer logs, running Windows services, and performance counters.
* Executes administrative PowerShell automation scripts securely.

---

## Quickstart

### Prerequisites
* **Python 3.11+** (Python 3.12 recommended)
* **Node.js 18+** & npm (for `ai-dev-hub`)
* **Rust & Cargo** (for building the Tauri desktop app)
* **MSVC C++ build tools** (Windows — VS 2022 Community / Build Tools, *"Desktop development with C++"*)

### Download Installer
Prebuilt Windows NSIS installers are published on the [Releases](https://github.com/ejozzz/ai-dev-hub/releases) page (built automatically by GitHub Actions on each `v*` tag).

### Run from Source (Windows)
```bash
git clone https://github.com/ejozzz/ai-dev-hub.git
cd ai-dev-hub/ai-dev-hub
run-dev.bat
```

---

## Security & Local-First Philosophy
* **Zero Telemetry**: All diagnostics, code parsing, and queries run strictly on your local machine.
* **Read-Only Safeguards**: Infrastructure and database connectors isolate read introspection from write actions.
* **Isolated Credentials**: Sensitive tokens, `.env` files, and local databases are `.gitignore`d and stored outside the repo.

---

## License
MIT License. Free and open source for personal and enterprise AI workflows.
