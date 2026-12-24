# AI Dev Hub — Overview

A local, desktop application that helps developers run and manage the **code-context
MCP server** (and related MCP servers like GitLab) on their own machine, keep repo
indexes in sync with the branch they're working on, and generate the config needed
to plug those MCP servers into their IDE.

This document set is the development specification. Build from these docs.

## Document index

| Doc | What it covers |
|-----|----------------|
| `00-overview.md` | Vision, scope, principles, glossary (this doc) |
| `01-architecture.md` | Components, process model, **port-free** design, data flow |
| `02-tech-stack.md` | Why Tauri, Rust crates, UI framework, project layout, packaging |
| `03-features.md` | Feature-by-feature specs + IDE config templates |
| `04-integration.md` | How the hub drives `cc_serve`/CLI + MCP tools it consumes |
| `05-data-model.md` | Settings, persistence, hub state (repos, toggles, jobs) |
| `06-roadmap.md` | Milestones, MVP scope, testing, open decisions |

## Vision

A developer installs the Dev Hub. From one place they can:

- **Start / stop / restart** the code-context MCP engine.
- See all their **repos**, each repo's **index status**, embedding **progress**, and
  whether the index is **stale** vs the currently checked-out branch (incl. submodules).
- Toggle **auto-sync**: when a repo's branch changes, the hub re-indexes it so the
  IDE's answers stay correct.
- **Generate MCP config** (copy-paste) for Claude Code, Kiro, Qoder, and VS Code —
  for both the code-context MCP and the GitLab MCP.
- **Compare branches** (e.g. `uat` vs `sit`) and view index/branch status via the
  MCP tools, right in the hub UI.

## Scope (v1)

In scope:

- Supervise a hub-owned `cc_serve` process (for the hub's own dashboard queries).
- Repo management UI: list, add (index), refresh, remove, status.
- Git branch/submodule watching with an auto-sync toggle (per repo + global).
- Copy-paste MCP config generation for the four IDEs + GitLab MCP.
- Dashboard views backed by `repo_status` and `compare_refs`.
- Windows first; architecture cross-platform ready.

Out of scope (v1):

- Any central server, telemetry, or cloud sync. **100% local.**
- Writing directly into IDE config files (we *generate* config for the user to
  paste — see rationale in `03-features.md`).
- Hosting a *shared* network-accessible MCP endpoint (see the model A/B decision in
  `01-architecture.md`; v1 uses model A = IDE-spawned stdio + hub-owned engine for
  its own UI).
- Authoring/replacing the GitLab MCP (we only generate its config and, optionally,
  read from it).

## Principles

1. **Local-first.** Everything runs on the dev's PC. No account, no server, no
   network except the user's own GitLab (via the separate GitLab MCP).
2. **Port-free.** The app must never open a listening TCP port. All inter-process
   communication uses stdio pipes (MCP), OS IPC (UI↔backend), or child-process
   spawning. This permanently avoids firewall/port-block problems. See
   `01-architecture.md#port-free`.
3. **The hub orchestrates; the engine does the work.** The code-context MCP stays a
   passive engine (index, search, tools). The hub decides *when* (watch, toggle) and
   *how to connect* (config generation). Never duplicate engine logic in the hub.
4. **Two MCPs, cleanly separated.** code-context (local, no creds) and GitLab
   (authenticated, network) remain separate servers. The hub configures both; the
   agent/IDE composes them.
5. **Non-destructive.** The hub never modifies user source code. Indexing writes only
   to each repo's `.code-context/` directory. Config is generated for copy-paste,
   not force-written.
6. **Fail visible, not silent.** Stale indexes, failed jobs, or a stopped engine are
   surfaced in the UI with actionable hints — never hidden.

## Glossary

- **code-context MCP** — the local code-intelligence server in this repo (`cc_serve`,
  `cc_index`, `cc_refresh`). Indexes repos, exposes search/graph/status/compare tools.
- **GitLab MCP** — a separate, authenticated MCP server for GitLab (MR diffs,
  pipelines). The hub generates its config; it is not part of this project.
- **Engine** — the code-context MCP process the hub supervises for its own dashboard.
- **Repo** — a git working tree the user indexes. May contain **submodules** (each a
  nested git repo with its own branch), which the status tooling tracks.
- **Stale** — the checked-out branch/commit (root or any submodule) differs from what
  was indexed; a refresh is needed.
- **Auto-sync** — hub feature: on branch change, automatically run a refresh.
- **stdio transport** — MCP over stdin/stdout pipes between an IDE and a spawned
  server. No port involved.
