# AI Dev Hub

Local desktop workbench (**Tauri v2 + React 18 + TypeScript + Tailwind CSS v4**) for supervising and interacting with the **AI MCP Assistant** ecosystem: `code-context`, `mcp-memory`, `db-connector`, `RHEL-MCP`, `winserver-connector`, `mcp-log-reader`, and GitLab / Release Audit.

Local-first and **port-free** — the app opens no listening TCP socket in production (UI ↔ Rust via Tauri IPC; engines communicate over stdio JSON-RPC). See `docs/` for the design spec (`00-overview` → `06-roadmap`).

## Status

Current version: **`v0.11.0`** — rebuilt on the **Graphite Workbench** design system (frameless custom titlebar, Tailwind CSS v4, `lucide-react`, bundled `Inter` & `JetBrains Mono`, dark/light themes, `Ctrl+K` command palette, collapsible `Ctrl+B` sidebar).

### Workbenches

- **Home (Dashboard)** — Daemon-style overview of all 6 managed MCP engines with inline Start / Stop / Restart switches and repo index status.
- **Hub Engine (`code-context`)** — Dense repository index table with incremental refresh (`refresh_repo`), full re-index, job polling, and 340px inspector drawer. Supports Python, JS/TS, Java, C#, Go, Rust, Kotlin, PHP, Ruby, C/C++, Dart, SQL, UI views/templates, and docs.
- **GitLab & Release Audit** — MR review, branch/ref comparison workbench, unified diff viewer, and local `git` patch-id Release Audit reconciliation.
- **RHEL Server (`RHEL-MCP`)** — Real multi-tab interactive SSH PTY workbench powered by native Rust `russh` + `xterm.js` (reuses encrypted `~/.rhel_mcp/hosts.json` via `fernet`, no Python needed). Supports `sudo` password prompts, `vim`/`nano`/`top`/`htop`/`less`, `tail -f`, `Ctrl+C`/`D`/`Z`, key/password/PAM keyboard-interactive auth, dynamic window resize, client-side ghost-text autocomplete (seeded from remote `~/.bash_history`, `compgen -c`, local history, and live Remote Files entries; `Tab`/`→`/`End` to accept, auto-suppressed on `vim`/`sudo`), native remote **View / Edit** file modal (`rhel_read_file`/`rhel_write_file` with line numbers, `Ctrl+S`, SELinux/perms preservation, read-only tail for >2 MiB logs), right-click file/folder context menu, and toggleable two-way folder sync (OSC 7 + bash title tracking, FIFO write serialization).
- **Database (`db-connector`)** — 3-pane read-only **Oracle & MongoDB** explorer with schema/database filter, table/collection browser, CSV/JSON copy, line-numbered Oracle **SQL IDE** (`sql-formatter` PL/SQL formatting, syntax highlighting, context-aware autocomplete), and MongoDB **Host/Port & URI** connections with a **Visual Filter & Search Bar** (quick text search, plain-English operators, smart type coercion, `Find`/`Count`/`Distinct`/`Group & Count`) plus a 1-click **Visual | JSON** toggle.
- **Windows Server (`winserver-connector`)** — Host rail, PowerShell / IIS / Services / Events / Log Tail tabs, and 1-click native Windows **RDP** launcher (`mstsc.exe`, no plaintext password stored in `.rdp` files).
- **Memory Engine (`mcp-memory`)** — Human-readable viewer for recalled memories, learned style profiles, and project knowledge (supports both bundled markdown and JSON outputs, with filter boxes and a Raw JSON toggle).
- **Log Reader (`mcp-log-reader`)** — 3-zone incident explorer with folder picker, file tree, and colorized `ERROR`/`WARN` log stream.
- **Settings & IDE Config** — Connection settings, active project/GitLab settings, copy-paste MCP config generator (Kiro, Claude Code, Qoder, VS Code, GitLab MCP), and About/diagnostics copy.

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+K` / `Cmd+K` | Open Command Palette |
| `Ctrl+B` / `Cmd+B` | Toggle sidebar |
| `Ctrl+Space` | Trigger SQL autocomplete (Database) |
| `Shift+Alt+F` / `Ctrl+Shift+F` | Format SQL query (Database) |
| `Ctrl+Enter` | Run selected or full SQL query (Database) |
| `Tab` / `→` / `End` | Accept ghost autocomplete suggestion in RHEL terminal (falls back to bash `Tab`) |
| `Ctrl+Shift+C` / `Ctrl+Shift+V` | Copy / paste in RHEL terminal (`Ctrl+C` sends SIGINT) |
| `Ctrl+S` | Save open file in RHEL remote file editor |
| `Ctrl+L` | Clear screen (native in RHEL SSH shell) |

## Prerequisites

- **Node.js** 18+ and npm.
- **Rust** (stable) via rustup.
- **MSVC C++ build tools** (Windows) — Visual Studio 2022 Community or Build Tools 2022 with the **"Desktop development with C++"** workload (provides `msvcrt.lib` and Windows SDK libs).
- **git** on `PATH` (used by compare/status and Release Audit features).

## Quick Start (Windows)

Double-click or run:

```bat
run-dev.bat
```

`run-dev.bat` automatically installs `node_modules` if missing, loads the VS 2022 `vcvars64.bat` environment, and runs `npm run tauri:dev`.

### Toolchain note (Windows linker)

If `cargo` fails with `fatal error C1083: Cannot open include file: 'excpt.h'` or `LNK1104: cannot open file 'msvcrt.lib'`, the linker picked an MSVC install without desktop C++ libraries (e.g., VS Insiders). Use one of:

1. **`run-dev.bat`** (one-click dev launch), or
2. **Helper wrapper** for arbitrary Cargo/Tauri commands:
   ```bat
   scripts\with-msvc.bat cargo check --manifest-path src-tauri\Cargo.toml
   scripts\with-msvc.bat cargo test --manifest-path src-tauri\Cargo.toml
   scripts\with-msvc.bat npm run tauri:dev
   ```
3. Or run from a **Developer PowerShell for VS 2022** window.

App icons live in `src-tauri/icons/` (generated with `npx tauri icon src-tauri/icon-source.png`).

## Develop & Build

```bash
npm install
npm run build        # builds the UI (TypeScript + Vite) — no MSVC needed
npm run tauri:dev    # launches the desktop app (Rust backend + UI; needs MSVC on Windows)
npm run tauri:build  # produces a Windows installer (.msi / NSIS)
```

Version bumps:

```bash
npm run release:patch   # or release:minor / release:major
```

### Rust tests

```bash
scripts\with-msvc.bat cargo test --manifest-path src-tauri\Cargo.toml
```

## Layout

```text
ai-dev-hub/
├── run-dev.bat                  # one-click Windows dev launcher (npm + VS 2022 MSVC + tauri:dev)
├── docs/                        # design spec (00-overview → 06-roadmap)
├── scripts/                     # with-msvc.bat, bump-version.mjs
├── public/                      # favicon.png
├── src/                         # React 18 + TypeScript + Tailwind CSS v4 UI
│   ├── api/backend.ts           # typed Tauri invoke() wrappers + FastMCP result unwrapping
│   ├── assets/                  # app logo, trimmed lockup, sidebar mark
│   ├── design/tokens.css        # Graphite Workbench dark/light CSS variables & SQL syntax tokens
│   ├── hooks/useIndexJobs.ts    # unified indexing job poller
│   ├── store/gitlabProject.ts   # Zustand GitLab project state
│   └── components/
│       ├── ui/                  # primitives, Overlay, EngineHeaderBar, WindowControls, CommandPalette
│       ├── Dashboard.tsx        # daemon overview
│       ├── EngineScreen.tsx     # Hub Engine wrapper
│       ├── RepoDashboard.tsx    # repo index table + inspector drawer
│       ├── DbScreen.tsx         # 3-pane Oracle SQL & MongoDB visual/JSON explorer
│       ├── MongoVisualBuilder.tsx # MongoDB visual filter & search bar
│       ├── SqlEditor.tsx        # SQL/JSON formatter, highlighter & autocomplete
│       ├── RhelScreen.tsx       # MobaXterm-style SSH tabs & two-way folder browser
│       ├── RhelTerminalTab.tsx  # xterm.js + FitAddon real PTY session tab + ghost autocomplete
│       ├── RemoteFileModal.tsx  # MobaXterm-style remote file viewer & editor (Ctrl+S)
│       ├── WinScreen.tsx        # Windows Server workbench + RDP launcher
│       ├── MemoryScreen.tsx     # human-readable memory / style / project viewer
│       ├── LogReaderScreen.tsx  # 3-zone incident log explorer
│       ├── GitlabScreen.tsx     # MR detail, CompareWorkbench, ReleaseAudit, UnifiedDiff
│       ├── ConfigGenerator.tsx  # IDE MCP config snippets
│       └── SettingsScreen.tsx   # connection, GitLab, active project, About/diagnostics
└── src-tauri/                   # Rust / Tauri v2 backend
    ├── icons/                   # generated desktop app icons
    └── src/
        ├── engine/              # MCP supervisor, stdio client (FastMCP unwrap), locators
        ├── gitlab/              # GitLab API client, auth, Release Audit
        ├── rhel_pty/            # native russh SSH PTY manager & Fernet credential reader
        ├── commands.rs          # IPC commands (incl. rhel_pty_*, win_open_rdp)
        ├── configtpl.rs         # IDE config templating
        ├── state.rs             # shared app state
        ├── store.rs             # per-OS settings storage
        ├── lib.rs               # command registration & app builder
        └── main.rs              # entrypoint
```

## Principles (enforced)

- **No listening port** in production (UI ↔ backend = Tauri IPC; engines = stdio).
- Hub **generates** IDE config (copy-paste); never edits IDE files directly.
- Hub orchestrates; each MCP engine owns its own indexing, storage, and queries.
- Destructive remote operations stay behind confirmation gates (Windows PowerShell/IIS/Services confirms).
- Never modifies user source; secrets and RDP passwords are never stored in plaintext.
