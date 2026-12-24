# Dev-Hub Integration Guide

How a desktop "dev hub" app hosts this MCP server, registers it into IDEs, and
drives branch-aware re-indexing. Everything here is **local, no network** — one
index per repo lives at `<repo>/.code-context/`.

## Roles

- **MCP server (this project)** — the engine. Indexes repos, answers queries over
  stdio, exposes tools (`search_code`, `find_symbol`, `callers_of`, `repo_status`,
  `index_repo`, `refresh_repo`, ...). It is **passive**: it never watches git or the
  filesystem on its own.
- **Dev hub (your desktop app)** — the orchestrator. It watches for branch changes,
  owns the on/off toggle, registers the MCP into IDEs, and triggers indexing/refresh
  by shelling out to the CLI. It decides *when*; the MCP does the *work*.

```
 ┌────────────┐  writes mcp.json   ┌──────────────┐  stdio   ┌──────────────┐
 │  Dev Hub   │───────────────────▶│     IDE      │─────────▶│  cc_serve    │
 │ (desktop)  │                    │ (MCP client) │          │ (MCP engine) │
 │            │   shells out       └──────────────┘          └──────┬───────┘
 │  watches   │   cc_index/cc_refresh ─────────────────────────────▶│ same
 │  git +     │                                                     │ .code-context
 │  toggle    │◀──── reads repo_status (stale?) ────────────────────┘ index on disk
 └────────────┘
```

## 1. Registering the MCP into an IDE (`mcp.json`)

The hub writes an MCP client config pointing at the installed `cc_serve`
executable. Paths must be absolute; on Windows, JSON requires `\\` escaping.

### Kiro

- Workspace scope: `<workspace>/.kiro/settings/mcp.json`
- User scope: `~/.kiro/settings/mcp.json`

```jsonc
{
  "mcpServers": {
    "code-context": {
      "command": "C:\\Program Files\\DevHub\\code-context\\.venv\\Scripts\\cc_serve.exe",
      "args": ["--repo", "C:\\work\\my-repo"],
      "disabled": false
    }
  }
}
```

### Generic MCP clients (Claude Desktop, Cursor, etc.)

Same shape — a `mcpServers` map with `command` + `args`. Only the config file
location differs per client. The hub should keep a small per-IDE table of config
paths and merge (not overwrite) its `code-context` entry into any existing file.

### Multi-repo in one server

Repeat `--repo` per repository the server should serve at launch:

```jsonc
"args": ["--repo", "C:\\work\\backend", "--repo", "C:\\work\\frontend"]
```

Or omit `--repo` entirely — on startup the server auto-re-attaches every repo it has
previously indexed (persisted registry at `~/.code-context/registry.json`), plus any
`repo_roots` in `config.yaml` that already have an index.

## 2. Launch command reference

`cc_serve` is the stdio MCP entry point. Stable flags:

| Flag | Meaning |
|------|---------|
| `--repo <path>` | Serve this repo (repeatable). Omit to auto-attach known repos. |
| `--config <path>` | Path to a `config.yaml` (languages, embedder, budgets). |
| `--watch` | Optional built-in watchdog auto-sync. **Do NOT use when the hub owns watching** — it would double up. Leave off; the hub uses `cc_refresh`. |

Indexing/refresh CLIs the hub shells out to (separate processes — safe alongside a
running server; a single-writer lock serializes writes):

| Command | Meaning |
|---------|---------|
| `cc_index --repo <path>` | Full index (first time). Add `--install-hooks` to also add a git post-commit hook, or skip it since the hub watches. |
| `cc_refresh --repo <path>` | Incremental re-sync — only changed files. Run this after a branch switch / pull. Fast; no-op returns in ~ms. |

A live MCP server **automatically sees** the results of a separate-process
`cc_refresh` on its next query — no restart needed (verified: DB reads via WAL, and
graph tools reload their cache when edges change).

## 3. Branch-detection loop (with the on/off toggle)

The hub watches each registered repo's `.git/HEAD` (branch pointer) and/or polls,
gated by its toggle:

```
on git HEAD change for <repo> (and auto-sync toggle is ON):
    run:  cc_refresh --repo <repo>
    # the IDE's live server now reflects the new branch automatically
```

To *show the user* whether the index matches the checked-out branch (e.g. a status
badge, or to prompt "refresh?" when the toggle is OFF), call the `repo_status` tool
(or read the same info directly — it's in the DB `meta` + local git):

`repo_status(repo)` returns:

```jsonc
{
  "repo": "my-repo",
  "indexed": true,
  "files": 6049,
  "embeddings": { "done": 91000, "total": 91000, "percent": 100 },
  "git": {
    "is_git": true,
    "indexed_branch": "dev",       // branch the index was built from
    "indexed_commit": "85545355f05b",
    "current_branch": "uat",       // branch checked out right now
    "current_commit": "1a2b3c4d5e6f",
    "detached": false
  },
  "stale": true,                    // current != indexed  -> hub should offer refresh
  "hint": "Index is for branch 'dev' but 'uat' is checked out. Run refresh_repo ..."
}
```

- `stale = true` → the checked-out branch or commit differs from what was indexed.
  With the toggle ON, the hub auto-runs `cc_refresh`; with it OFF, show the `hint`.
- `stale = null` → the index predates branch tracking (built by an older version);
  a single `cc_refresh` records the branch and clears this.

### Git submodules

If the indexed folder is a repo that contains **git submodules** (e.g. a `my-app`
umbrella repo with `backend/` and `frontend/` submodules), `repo_status` tracks the
root **and each submodule** independently. Changing a branch inside a submodule —
even when the root branch is unchanged — sets `stale = true` and lists the affected
submodule(s):

```jsonc
{
  "stale": true,
  "stale_submodules": ["backend"],
  "git": {
    "current_branch": "master",            // root unchanged
    "submodules": [
      { "path": "backend",  "indexed_branch": "main", "current_branch": "dev",  "stale": true },
      { "path": "frontend", "indexed_branch": "main", "current_branch": "main", "stale": false }
    ]
  },
  "hint": "Submodule(s) changed since indexing: backend (main->dev). Run refresh_repo ..."
}
```

The hub can watch each submodule's `.git/HEAD` too, or simply poll `repo_status` and
react to `stale`. (Alternatively, index each submodule as its own repo for fully
independent per-repo status — both patterns work.)

## 6. Comparing two branches (`compare_refs`)

To diff two branches/tags/commits directly — e.g. `uat` vs `sit` — without an MR,
use the `compare_refs` tool. It is **local, no network**: it diffs refs already on
disk (fetched remote-tracking refs work, e.g. `origin/release/pfmfvf/uat`).

```jsonc
{
  "tool": "compare_refs",
  "ref_a": "origin/release/pfmfvf/sit",   // base
  "ref_b": "origin/release/pfmfvf/uat",   // compared against base
  "repo": "my-monorepo/backend"        // repo name OR an absolute path
}
```

Returns file-level changes (added/modified/deleted + line counts) **and**
symbol-level changes — which functions/classes/methods were added, removed, or had
their signature modified. Example: a raw diff of "+456/-2819 lines" becomes "these 3
scheduler methods were removed, `createLetterOfUndertakingByCaseNo` was modified."

- Refs must exist locally; if not, the tool returns a clear "fetch it first" error.
- For **merge-request** review (diffs within an MR, pipelines, approvals), use the
  separate **GitLab MCP** — this tool complements it for arbitrary branch-to-branch
  comparison. Keep the two MCPs separate (local engine vs. authenticated GitLab API).

## 4. Recommended hub responsibilities vs. MCP

| Concern | Owner |
|---------|-------|
| Watch git / filesystem for branch changes | **Hub** |
| On/off toggle for auto-sync | **Hub** |
| Write/merge IDE `mcp.json` | **Hub** |
| Trigger indexing/refresh | **Hub** (shells out to `cc_index` / `cc_refresh`) |
| Actual parsing, indexing, embeddings, graph | **MCP** |
| Answer queries over stdio | **MCP** |
| Report indexed-vs-current branch / stale flag | **MCP** (`repo_status`) |
| Auto-attach known repos on restart | **MCP** (persisted registry) |

Do **not** enable the MCP's own `--watch` daemon when the hub watches — pick one
watcher to avoid duplicate refreshes.

## 5. Concurrency & safety notes

- **Single writer:** all write paths (`cc_index`, `cc_refresh`) take an OS advisory
  lock at `<repo>/.code-context/.writer.lock`. Concurrent writes to the same repo
  wait; different repos run in parallel. The read-only server never writes.
- **Cross-process visibility:** confirmed — a running server reflects a separate
  process's committed refresh without restart.
- **Re-attach is instant:** if a repo already has an index, `index_repo` (or server
  startup) re-attaches in ~0.1s; it does not rebuild. Use `cc_refresh` to pick up
  code changes, `cc_index --force`/`index_repo force=true` only to rebuild.
- **Storage:** the index lives beside the source under `.code-context/` and is
  git-ignored automatically. Use `remove_repo` (deletes the index, frees space) to
  clean up.
