# AI Dev Hub — Roadmap, MVP & Open Decisions

## Milestones

### M0 — Skeleton (walking skeleton, no features)
- Tauri app boots; UI ↔ Rust IPC works; **zero listening ports** verified (inspect
  built app, confirm no socket).
- Settings load/save (`settings.json`); per-OS data dir.
- "Locate engine" flow: find or set `cc_serve` path.
- **Exit criteria:** app opens, saves a setting, finds the engine binary.

### M1 — Engine control + repo list (read-only dashboard)
- Supervisor: start/stop/restart the hub engine (`cc_serve` over stdio); health poll.
- MCP stdio client: `initialize`, `tools/list`, `tools/call`.
- `list_repos` + `repo_status` → render RepoList + RepoStatusCard (branch, submodules,
  stale, embedding %).
- **Exit criteria:** start engine, see real repos + status for the user's actual
  `my-monorepo` (root + backend/frontend submodule branches).

### M2 — Indexing with live progress
- `index_repo` / `refresh_repo` (background) + `index_status` polling → progress bars
  with percent/ETA/phase; `queryable` badge.
- Add/Refresh/Remove actions; report `errors`/`error_files`.
- **Exit criteria:** index a repo and watch percent/ETA move; refresh shows phases;
  remove frees space.

### M3 — Git watching + auto-sync toggle
- `notify` watchers on `.git/HEAD` + submodule HEADs; debounce.
- Global + per-repo auto-sync; on branch change → refresh (or mark stale if off).
- **Exit criteria:** switch a branch (incl. a submodule) → hub detects it; with
  auto-sync on it refreshes and clears stale; with it off it shows stale + hint.

### M4 — Config generator
- IDE picker (Kiro / Claude Code / Qoder / VS Code) + GitLab MCP; copyable snippet
  with correct shape + placement note; Windows path escaping.
- **Exit criteria:** generate a valid snippet for each IDE; paste into Kiro works
  end-to-end.

### M5 — Compare view
- `compare_refs` UI: ref pickers (local branches), summary, files, symbol changes;
  "fetch first" handling.
- **Exit criteria:** compare `sit` vs `uat` on the backend submodule and see file +
  symbol changes.

### M6 — Polish + packaging
- Windows installer (`.msi`/NSIS), code-signing; logs viewer; error states; theming.
- Optional: bundled-engine installer variant (ships prebuilt Python engine).
- **Exit criteria:** clean install on a fresh Windows box, no manual setup beyond
  (optionally) locating a Python engine.

## MVP definition (first useful internal release)

**M0 + M1 + M2 + M4.** That gives: control the engine, see repos/status, index with
progress, and generate IDE config. Auto-sync (M3) and compare (M5) are fast-follows.
Rationale: config generation + status + indexing is the minimum that makes the hub
worth opening instead of using the CLI.

## Testing strategy

- **Rust unit tests:** config templating (snippet correctness per IDE), git state
  parsing (branch/submodule), settings (de)serialization + migration.
- **MCP client tests:** against a real `cc_serve` on a fixture repo (spawn, initialize,
  call each consumed tool, assert shapes match `04-integration.md`).
- **Watcher tests:** simulate `.git/HEAD` change → debounced event fires; submodule
  HEAD change detected.
- **E2E (manual checklist per milestone):** the exit criteria above, run on the real
  `my-monorepo` (root + submodules) since it exercises the hard cases.
- **Port-free assertion:** an automated check that the built app opens no TCP
  listener (e.g. `netstat` diff around launch in CI/manual QA).

## Stack fallback (if no Rust capacity)

If the team cannot staff Rust: build with **Electron + Node** using the same
architecture and the same **port-free rules**:
- `child_process` for engine/CLI, `chokidar` for git watching, a hand-rolled stdio
  JSON-RPC client for MCP, `keytar` for the token.
- Everything in this doc set still applies; only the backend language changes.
- Accept the larger binary / higher RAM. Migrate to Tauri later if footprint matters.

## Open decisions (resolve before/along the build)

1. **Model B (hub-hosted shared engine) — do we ever want it?**
   v1 is Model A (IDE-spawned + hub's own engine). If users insist the hub *fully*
   controls a single shared engine, add a **named-pipe** transport (Windows,
   port-free) — not HTTP. Decision: defer to post-MVP; revisit if requested.

2. **Engine distribution: bundled vs. installed.**
   MVP defaults to "installed" (user provides a Python env with `code-context`).
   Bundled (PyInstaller/prebuilt venv, ships torch) is a bigger installer — build it
   for M6 if zero-setup is required for non-technical users.

3. **Exact IDE config file locations/shapes for Claude Code, Qoder, VS Code.**
   Kiro is known (`.kiro/settings/mcp.json`). Confirm the current config path + key
   name (`mcpServers` vs a variant) for the other three at build time and encode in
   `configtpl.rs`. Treat these as data, easy to update.

4. **GitLab MCP launch command.**
   The generator needs the exact command/args for the GitLab MCP the team uses.
   Capture it once and template it (with token/URL placeholders).

5. **Auto-fetch on compare?**
   `compare_refs` needs refs present locally. Should the hub offer a one-click
   `git fetch` when a ref is missing? Proposed: yes, but only on explicit user click
   (network action, must be intentional). Confirm.

6. **How aggressively to auto-sync.**
   On every HEAD change, or only on branch switch (not every commit)? Proposed:
   trigger on branch OR commit change but debounce; let the user tune debounce in
   settings. Confirm default.

## Definition of done (project-level)

- Runs on Windows dev PCs with no listening port, no central server.
- Controls the hub engine; shows accurate per-repo status incl. submodule branches.
- Indexes/refreshes with visible progress; auto-syncs on branch change (toggle).
- Generates valid MCP config for the four IDEs + GitLab MCP.
- Compares two branches with file + symbol changes.
- Never modifies user source or IDE files without explicit action; secrets kept out
  of plaintext.
