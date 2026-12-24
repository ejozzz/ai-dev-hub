# 🤖 AI MCP Assistant

> **A Comprehensive, Production-Grade Model Context Protocol (MCP) Ecosystem & Desktop Control Center**

`ai-mcp-assistant` is an integrated suite of autonomous Model Context Protocol (MCP) servers, diagnostic harnesses, and a desktop management cockpit designed to empower AI coding agents (Claude, Antigravity, Cursor, Windsurf, Copilot) with deep sensory, system, database, and design capabilities.

---

## 🏛️ Ecosystem Architecture

```mermaid
flowchart TD
    subgraph Cockpit ["Desktop Cockpit"]
        Hub["AI Dev Hub (Tauri v2 + React)"]
    end

    subgraph Agents ["AI Agent Environment"]
        Agent["Antigravity / Claude / Cursor / Windsurf"]
    end

    subgraph DesignLab ["Autonomous Design Studio"]
        UIUX["uiux-design-harness\n(17 Tools, Self-Healing, Motion, Storybook)"]
    end

    subgraph Intelligence ["Memory & Code Intelligence"]
        Mem["mcp-memory\n(Facts, Styles, Personas, SQLite)"]
        Code["code-context\n(Tree-sitter, Hybrid AST, Vectors)"]
    end

    subgraph Infrastructure ["Infrastructure & Telemetry Connectors"]
        Log["mcp-log-reader\n(Ultra-fast Zip & Log Analyzer)"]
        RHEL["RHEL-MCP\n(Linux / SSH System Inspector)"]
        Win["winserver-connector\n(WinRM / Windows Server)"]
        DB["db-connector\n(Read-only Schema & SQL Inspection)"]
    end

    Hub -.->|Supervises & Configures| UIUX
    Hub -.->|Supervises & Configures| Mem
    Hub -.->|Supervises & Configures| Code
    Hub -.->|Supervises & Configures| Log
    Hub -.->|Supervises & Configures| RHEL
    Hub -.->|Supervises & Configures| Win
    Hub -.->|Supervises & Configures| DB

    Agent <===>|stdio JSON-RPC| UIUX
    Agent <===>|stdio JSON-RPC| Mem
    Agent <===>|stdio JSON-RPC| Code
    Agent <===>|stdio JSON-RPC| Log
    Agent <===>|stdio JSON-RPC| RHEL
    Agent <===>|stdio JSON-RPC| Win
    Agent <===>|stdio JSON-RPC| DB
```

---

## 📦 What's Inside the Ecosystem

### 1. 🎨 `uiux-design-harness` — Autonomous UI/UX Design Studio
An industry-grade, autonomous design laboratory that eliminates generic "AI-slop" templates and establishes a closed-loop visual feedback system:
* **Autonomous Self-Healing (`uiux_auto_repair_component`)**: Programmatically diagnoses markup flaws (touch targets `< 44px`, low contrast, missing focus rings) and rewrites them into 100/100 Elite A+ compliance.
* **Universal Component Transpiler (`uiux_transpile_component`)**: Compiles sandboxed Tailwind HTML into idiomatic **React 19 TSX** (with Lucide auto-imports), **Vue 3 SFC**, **Svelte 5** (with runes), and **Flutter Dart**.
* **Micro-Motion Physics (`uiux_generate_motion_spec`)**: Generates calibrated spring curves (`snappy`, `bouncy`, `fluid`), CSS keyframe shimmers, and stagger matrices.
* **Interactive Storybook App (`uiux_export_design_book`)**: Single-file standalone HTML design guide with live swatches, typography scales, component preview, and dark/light toggles.
* **Sensory Verification**: 5-state interaction matrix strips, 2x2 colorblindness simulation, dual-theme side-by-side canvas, and algorithmic craft critique ($\ge 2.0\times$ type scale, modular 8px grid).

### 2. 🖥️ `ai-dev-hub` — Desktop Management Cockpit
A local desktop workbench (`v0.8.0`) built with **Tauri v2**, **React 18**, and **Tailwind CSS v4** (Graphite Workbench UI):
* Supervises all 6 background MCP engines with inline Start / Stop / Restart controls and a `Ctrl+K` command palette.
* Built-in workbenches: Hub Engine repo index & incremental refresh, Oracle **SQL IDE** (formatter, highlighting, autocomplete), MobaXterm-style **RHEL SSH** terminal & folder browser with Smart Guard, **Windows Server** manager with 1-click native **RDP** (`mstsc.exe`), human-readable **Memory** viewer, **Log Reader**, and **GitLab Release Audit**.
* Generates copy-paste IDE MCP configuration snippets for Kiro, Claude Code, Qoder, and VS Code.
* Double-click `ai-dev-hub/run-dev.bat` on Windows to launch in dev mode (automatically loads VS 2022 MSVC). See [`ai-dev-hub/README.md`](ai-dev-hub/README.md) for full details.

### 3. 🧠 `mcp-memory` — Long-Term Agent Memory & Fact Storage
Private, local persistent memory for coding agents:
* **Evidence-Based Facts**: Saves verified project facts, architecture notes, and test commands into local SQLite databases.
* **Agent Personas**: Registers and manages specialized agent personas (`grek`, `bill`, `alex`, `jay`, etc.).
* **Style Learning**: Automatically tracks and enforces user code preferences, architectural rules, and design constraints across sessions.
* **Zero Cloud Dependency**: 100% private to the workstation.

### 4. 📜 `mcp-log-reader` — Incident Log & Zip Archive Analyzer
High-performance incident log and multi-zip archive analyzer:
* Built for rapid triage of massive, nested production log archives without manual decompression.
* Streams large multi-gigabyte log files with index-based seek and regex filtering.
* Automatically detects stack traces, error clusters, and timestamp anomalies.

### 5. 🐧 `RHEL-MCP` — Enterprise Linux Management Server
Secure Model Context Protocol server for managing Red Hat Enterprise Linux environments:
* Connects securely over SSH using identity key authentication.
* Inspects systemd services, CPU/memory pressure, journalctl logs, and kernel metrics.
* Sandboxed command execution with guardrails against destructive operations.

### 6. 🔍 `code-context` — Deep Codebase Intelligence Server
Local code intelligence and semantic graph engine:
* **Tree-Sitter AST Parsers**: Extracts symbols, functions, classes, and cross-file call edges.
* **Hybrid Search Engine**: Combines SQLite FTS5 lexical search with vector embeddings.
* **Graph Analysis**: NetworkX-powered dependency tracing for callers, callees, and change impact prediction.

### 7. 🗄️ `db-connector` — Read-Only Database Introspection
Gives AI agents safe, read-only introspection of target databases:
* Schema discovery: tables, views, constraints, columns, and foreign key relationships.
* Safe `SELECT` queries to justify source code behavior against actual data.
* Enforces strict read-only execution boundaries to prevent accidental mutations.

### 8. 🪟 `winserver-connector` — Windows Server Automation
Remote Windows host inspector and management server:
* Connects over WinRM using `pywinrm`.
* Queries Windows Event Viewer logs, running Windows services, and performance counters.
* Executes administrative PowerShell automation scripts securely.

---

## 🚀 Quickstart

### Prerequisites
* **Python 3.10+** (Python 3.12 recommended)
* **Node.js 18+** & npm / pnpm (for `ai-dev-hub`)
* **Rust & Cargo** (for building the Tauri desktop app)
* **Google Chrome** or **Microsoft Edge** (for Playwright headless rendering)

### Clone & Setup
```bash
# Clone the repository
git clone https://github.com/ejozzz/ai-dev-hub.git
cd ai-dev-hub

# Install and test the UI/UX Design Harness
cd uiux-design-harness
pip install -e .
pytest tests/ -v

# Or launch the AI Dev Hub desktop app on Windows
cd ../ai-dev-hub
run-dev.bat
```

---

## 🔒 Security & Local-First Philosophy
* **Zero Telemetry**: All diagnostics, code parsing, and screenshot rendering occur strictly on your local machine.
* **Read-Only Safeguards**: Infrastructure and database connectors strictly isolate read introspection from write actions.
* **Isolated Credentials**: Sensitive tokens, `.env` files, and local databases are strictly `.gitignore`d.

---

## 📄 License
MIT License. Free and open source for personal and enterprise AI workflows.
