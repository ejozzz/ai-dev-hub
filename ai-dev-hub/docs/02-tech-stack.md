# AI Dev Hub — Tech Stack & Project Structure

## Chosen stack: Tauri 2 (Rust backend + web UI)

| Layer | Choice | Why |
|-------|--------|-----|
| Shell | **Tauri 2** | Small binary (~5–15MB), low RAM, **no production port**, first-class child-process control, cross-platform, secure command allow-listing. |
| Backend | **Rust** | Robust process supervision, fast fs/git watching, safe concurrency for the watcher + supervisor. |
| UI | **web (React + TypeScript + Vite)** | Familiar, fast to build dashboards; Svelte is a fine alternative if the team prefers lighter. |
| Styling | Tailwind CSS (or your team's pick) | Rapid dashboard UI. |
| State (UI) | Zustand or React Query | Simple store + polling of backend status. |

Why Tauri over Electron here: this is a **background dev tool** that sits alongside a
memory-hungry IDE + the Python indexer (torch). Tauri's low footprint matters, and
its child-process + IPC model is exactly what we need. If the team has **no Rust**
capacity at all, Electron (Node) is the documented fallback — same architecture, same
port-free rules, heavier binary (see `06-roadmap.md` "Stack fallback").

## Key Rust crates (backend)

| Crate | Purpose |
|-------|---------|
| `tauri` | app shell, IPC commands/events, bundler |
| `tokio` | async runtime for the supervisor + watcher + MCP client |
| `notify` | cross-platform filesystem watching (watch `.git/HEAD`, `.gitmodules`) |
| `git2` (libgit2) | read branch/commit/submodules without shelling to git (fallback to `git` CLI) |
| `serde` / `serde_json` | (de)serialize MCP JSON + settings |
| `tokio` process (`tokio::process::Command`) | spawn/manage `cc_serve`, `cc_index`, `cc_refresh` |
| `tracing` | structured logging to a file (never stdout of a child) |
| `directories` | per-OS config/data paths (`%APPDATA%`, `~/.config`, etc.) |

> The hub speaks MCP to `cc_serve` over stdio. Options: (a) a minimal hand-rolled
> JSON-RPC-over-stdio client (small, no dep), or (b) an existing Rust MCP client crate
> if one is mature enough at build time. Start with (a) — the protocol surface we use
> is tiny (`initialize`, `tools/list`, `tools/call`).

## Bundled dependencies

The hub ships/locates the **code-context engine** (Python). Two packaging options:

1. **Bundle a prebuilt engine** (recommended for end users): ship `cc_serve`/
   `cc_index`/`cc_refresh` as a self-contained build (PyInstaller onedir, or a
   prebuilt venv) inside the app resources. The hub points at these binaries. Pro:
   user needs nothing installed. Con: larger installer (torch is big).
2. **Use an existing install** (dev/advanced): the hub asks for / detects a Python
   env that has `code-context` installed and calls its console scripts. Pro: small
   installer. Con: user must install the engine first.

v1: support **both**, defaulting to (2) with a clear "engine not found → install /
locate" flow, and offer (1) as a bundled installer variant later. The engine path is
a hub setting (see `05-data-model.md`).

> Note: `git` is expected on the user's PATH for `compare_refs` and some git reads
> (libgit2 covers most, CLI is the fallback). The hub should detect git and warn if
> absent.

## Project structure

```
ai-dev-hub/
├── src-tauri/                     # Rust backend
│   ├── Cargo.toml
│   ├── tauri.conf.json            # app config, bundler, NO devPort in prod
│   └── src/
│       ├── main.rs                # app entry, register commands, start supervisor+watcher
│       ├── commands/              # #[tauri::command] fns exposed to the UI
│       │   ├── engine.rs          # start/stop/restart/status of hub engine
│       │   ├── repos.rs           # list/add/refresh/remove/status
│       │   ├── config_gen.rs      # generate mcp.json snippets per IDE
│       │   ├── compare.rs         # compare_refs passthrough
│       │   └── settings.rs        # read/write hub settings
│       ├── engine/                # MCP engine supervision + client
│       │   ├── supervisor.rs      # spawn/monitor/restart cc_serve
│       │   ├── mcp_client.rs      # stdio JSON-RPC client (initialize/list/call)
│       │   └── locate.rs          # find cc_serve/cc_index binaries or venv
│       ├── watcher/
│       │   ├── git_watch.rs       # notify on .git/HEAD + submodule HEADs; debounce
│       │   └── autosync.rs        # toggle-gated refresh trigger
│       ├── gitmeta.rs             # branch/commit/submodule read (git2 + CLI fallback)
│       ├── configtpl.rs           # IDE config templates (Kiro/Claude/Qoder/VSCode/GitLab)
│       ├── state.rs               # in-memory app state (repos, jobs, engine status)
│       └── store.rs               # persisted settings/state (serde_json on disk)
├── src/                           # web UI (React + TS)
│   ├── main.tsx
│   ├── App.tsx
│   ├── api/                       # thin wrappers over Tauri invoke()
│   ├── components/
│   │   ├── RepoList.tsx
│   │   ├── RepoStatusCard.tsx     # branch (root+submodules), stale, embedding %
│   │   ├── ProgressBar.tsx        # index/refresh percent + ETA
│   │   ├── AutoSyncToggle.tsx
│   │   ├── ConfigGenerator.tsx    # IDE picker + copyable snippet
│   │   ├── CompareView.tsx        # ref_a/ref_b picker + file/symbol diff
│   │   └── EngineControls.tsx     # start/stop/restart + health
│   ├── store/                     # UI state (zustand) + polling
│   └── styles/
├── package.json
├── vite.config.ts                 # dev only; prod serves bundled assets
└── README.md
```

## Packaging & distribution

- **Windows (first):** Tauri produces `.msi` / `.exe` (NSIS). Code-sign for SmartScreen.
- **macOS/Linux (later):** `.dmg` / `.AppImage`/`.deb`. Same codebase.
- **Auto-update:** Tauri updater (optional, still local — checks a static release
  feed you host; no telemetry). Out of scope for the first internal build.
- **Engine bundling variant:** a larger installer that includes the prebuilt Python
  engine (option 1 above) for zero-setup users.

## Non-negotiable build rules

1. **No listening socket in production.** Review `tauri.conf.json` and code so nothing
   binds a TCP port. Dev Vite port is stripped from prod.
2. **No child process inherits/writes to the UI's stdout.** Engine logs go to files
   under the hub's data dir; `cc_serve` logs to its own repo `.code-context/logs`.
3. **All fs writes are scoped** to hub data dir + generating config strings. Never
   write into an IDE's config file automatically (v1).
