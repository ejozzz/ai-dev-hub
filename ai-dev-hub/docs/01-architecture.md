# AI Dev Hub — Architecture

## Components

```
┌──────────────────────────────── AI Dev Hub (desktop app) ──────────────────────────────┐
│                                                                                          │
│   ┌───────────────────────┐        IPC (no port)        ┌──────────────────────────┐    │
│   │  UI (web: React/…)    │◀───────────────────────────▶│  Hub Backend (Rust)      │    │
│   │  - repo list          │   Tauri commands / events   │  - process supervisor    │    │
│   │  - status/progress    │                             │  - git watcher (notify)  │    │
│   │  - auto-sync toggle    │                             │  - config generator      │    │
│   │  - config generator UI│                             │  - MCP client (stdio)    │    │
│   │  - compare view       │                             │  - settings/state store  │    │
│   └───────────────────────┘                             └───────┬──────────────────┘    │
│                                                                  │                       │
└──────────────────────────────────────────────────────────────── │ ──────────────────────┘
                                                                   │ spawns / stdio
                          ┌────────────────────────────────────────┼───────────────────────┐
                          │                                         ▼                       │
                   ┌──────┴───────┐   spawn (one-shot)      ┌────────────────┐              │
                   │ cc_index /   │◀──────────────────────  │  cc_serve      │  (hub-owned  │
                   │ cc_refresh   │   child processes       │  MCP engine    │   long-lived)│
                   └──────┬───────┘                         └───────┬────────┘              │
                          │ writes                                  │ reads (stdio MCP)      │
                          ▼                                         ▼                       │
                   ┌───────────────────────────── <repo>/.code-context/ ───────────────────┘
                   │  index.db · graph_cache.pkl · logs        (one per repo, on disk)
                   └────────────────────────────────────────────────────────────────────────

        (separately) IDE (Kiro / Claude Code / Qoder / VS Code)
                          │ spawns its OWN cc_serve over stdio, using config the hub GENERATED
                          ▼
                   same <repo>/.code-context/ index on disk  ← cross-process refresh is safe (WAL)
```

Key point: **the IDE and the hub each spawn their own `cc_serve` over stdio, both
reading the same on-disk index.** A refresh triggered by the hub is visible to the
IDE's server on its next query (verified — WAL + graph-cache versioning). No shared
socket, no coordination beyond the per-repo single-writer lock.

## The MCP lifecycle decision (Model A vs B)

There are two ways an IDE could reach the MCP engine:

**Model A — IDE-spawned stdio (CHOSEN for v1).**
- Each IDE spawns its own `cc_serve` over stdio using generated config.
- The hub *also* runs its own `cc_serve` (stdio) purely to power its dashboard
  (`repo_status`, `compare_refs`, `list_repos`).
- "Start/stop the MCP" in the hub means start/stop **the hub's own engine process**
  (for the dashboard) and enable/disable auto-sync. The hub cannot stop the copy an
  IDE spawned — that's the IDE's lifecycle.
- **Port-free.** Everything is stdio + child processes.
- Multiple `cc_serve` readers on one repo are safe (read-only, WAL).

**Model B — Hub-hosted shared engine (NOT in v1).**
- The hub runs one long-lived `cc_serve` that *all* IDEs connect to.
- Requires a cross-process transport the IDE can attach to: a **named pipe**
  (Windows, port-free) or a **local HTTP/SSE endpoint** (uses a port).
- Gives the hub true start/stop of the single shared engine, but couples the IDEs to
  the hub being up, and (for HTTP) reintroduces the port concern.

**Why A for v1:** it is the standard MCP model, strictly port-free, resilient (an IDE
still works if the hub is closed), and the multi-reader-on-one-index property makes a
shared engine unnecessary for correctness. Model B is documented as a future option
(named-pipe transport) if users demand a single controllable engine — see
`06-roadmap.md`.

> Practical note on "start/stop the MCP": with Model A the crisp, honest UX is —
> the hub controls **its own** engine and **auto-sync**, and it **generates config**
> the user pastes to enable/disable the MCP in each IDE. The hub does not reach into
> a running IDE to stop its server.

## Port-free design {#port-free}

Hard rule: **the app opens no listening TCP socket in production.**

| Link | Mechanism | Port? |
|------|-----------|-------|
| IDE ↔ cc_serve | stdio (stdin/stdout pipes) | No |
| Hub UI ↔ Hub backend | Tauri IPC (commands + events) | No |
| Hub backend ↔ cc_serve (dashboard) | stdio (hub spawns a client) | No |
| Hub backend → cc_index / cc_refresh | child process spawn | No |
| Hub backend → GitLab MCP (optional) | that MCP's transport (its own concern) | — |
| GitLab MCP → GitLab server | outbound HTTPS (not a listener) | outbound only |

Dev-time caveat: the web UI dev server (Vite) uses a local port **during development
only**. The shipped build serves the UI from bundled assets via Tauri's internal
protocol — **no port in the installed app**. This is what permanently avoids the
"port auto-blocked" problem the user hit before.

## Process supervision

The hub backend owns a **supervisor** for its dashboard engine:

- **start(engine):** spawn `cc_serve` (stdio), perform MCP `initialize` handshake,
  mark healthy. Store child handle + PID.
- **stop(engine):** graceful shutdown (close stdin → wait → kill if needed).
- **restart(engine):** stop then start; used after the user changes languages/config.
- **health:** periodic `list_repos` ping; if the child died, mark stopped and surface
  in UI (with a Start button).
- **crash policy:** auto-restart with backoff (max N tries), then surface an error.

Indexing/refresh are **one-shot child processes** (`cc_index`, `cc_refresh`), not the
supervised engine. They run under the per-repo single-writer lock, so they are safe
alongside any number of reading engines. The hub tracks their progress by polling the
engine's `index_status` (when triggered via the engine) or by parsing CLI output.

> Recommended: trigger indexing through the **hub's engine MCP tools**
> (`index_repo`, `refresh_repo`, `index_status`) rather than raw CLI, so the hub gets
> the structured percent/ETA progress we built. Fall back to CLI only for headless
> scripting.

## Data flow — key sequences

### Branch change → auto-sync (toggle ON)

```
git watcher detects <repo>/.git/HEAD (or submodule HEAD) changed
   └─▶ hub checks auto-sync toggle (global AND per-repo)
         └─▶ if ON: call engine.refresh_repo(repo, background=true)
               └─▶ poll engine.index_status → update UI (percent/ETA/phase)
                     └─▶ on done: repo_status shows stale=false
         └─▶ if OFF: mark repo "stale" in UI, show "Refresh" button + hint
```

### Dashboard status refresh

```
UI opens / timer tick
   └─▶ hub calls engine.list_repos + engine.repo_status(each)
         └─▶ render: index state, files, embedding %, git branch (root+submodules), stale flag
```

### Generate IDE config

```
user picks IDE + repos in UI
   └─▶ hub templates the mcp.json snippet (see 03-features.md)
         └─▶ UI shows snippet with a Copy button (never writes the IDE's file)
```

### Compare branches

```
user picks repo + ref_a + ref_b (branch/tag)
   └─▶ hub calls engine.compare_refs(ref_a, ref_b, repo)
         └─▶ render file-level + symbol-level changes; link to read_range
```

## Failure & resilience

- **Engine down:** UI shows "Engine stopped" with Start; dashboard queries disabled.
- **Repo index missing/stale:** shown per-repo with the exact remedy (index / refresh).
- **Indexing error on a file:** engine already isolates per-file (never aborts a run);
  the hub surfaces `errors` / `error_files` from the job result.
- **Ref not fetched (compare):** engine returns a clear "fetch first" error; hub
  offers to run `git fetch` (explicit user action).
- **Git not installed / not a repo:** git features degrade gracefully; status shows
  "not a git repo", auto-sync disabled for that entry.
