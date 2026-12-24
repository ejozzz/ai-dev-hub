# AI Dev Hub — Engine Integration Contract

How the hub drives the code-context engine. Two channels: **CLI** (one-shot) and
**MCP tools over stdio** (preferred for structured results + progress).

> These contracts reflect the engine as built. Field names are stable; treat them as
> the integration surface. If the engine changes, update this doc alongside it.

## Channel 1 — CLI (one-shot processes)

The hub may shell out to these console scripts (from the engine's venv / bundle):

| Command | Args | Effect | Notes |
|---------|------|--------|-------|
| `cc_index` | `--repo <path>` `[--reembed]` `[--config <yaml>]` `[-v]` | Full index of a repo | prints `indexed=N deleted=N ...` |
| `cc_refresh` | `--repo <path>` `[--config <yaml>]` `[-v]` | Incremental sync (changed files only) | fast; no-op returns quickly |
| `cc_serve` | `--repo <path>` (repeatable) `[--config <yaml>]` | Start the MCP server (stdio) | the hub spawns this as its engine; IDEs spawn their own |

CLI is fine for scripting/headless, but it does **not** give the hub live percent/ETA.
For progress, prefer Channel 2.

## Channel 2 — MCP over stdio (preferred)

The hub spawns `cc_serve` and speaks MCP JSON-RPC over stdio. Handshake:

1. `initialize` → capabilities.
2. `tools/list` → confirm available tools.
3. `tools/call` with `{ "name": <tool>, "arguments": { ... } }` → result. The engine
   returns structured JSON in the tool result (the hub reads the `data`/structured
   content; a text fallback also carries JSON).

### Tools the hub consumes

Below: tool name, key args, and the shape the hub relies on. (Every tool also returns
a `usage_hint` string the hub can ignore.)

#### `list_repos`
- args: none
- returns: `{ repos: [{ name, root, indexed: bool, files: int }], default: str|null }`

#### `repo_status`
- args: `{ repo?: string }` (omit → all repos)
- returns (single repo):
```jsonc
{
  "repo": "backend", "root": "...", "indexed": true, "files": 4147,
  "embeddings": { "done": 91000, "total": 91000, "percent": 100 },
  "git": {
    "is_git": true,
    "indexed_branch": "main", "indexed_commit": "56e7b68f",
    "current_branch": "main", "current_commit": "56e7b68f",
    "detached": false,
    "submodules": [
      { "path": "backend", "indexed_branch": "main", "current_branch": "dev",
        "indexed_commit": "…", "current_commit": "…", "stale": true }
    ]
  },
  "stale": true,
  "stale_submodules": ["backend"],
  "hint": "Submodule(s) changed since indexing: backend (main->dev). Run refresh_repo ..."
}
```
- all-repos form: `{ repos: [ <status> ... ], stale_repos: [names] }`
- `stale`: `true`/`false`/`null` (null = index predates git tracking → refresh once).

#### `index_repo`
- args: `{ path: string, background?: bool=true, reembed?: bool=false, force?: bool=false }`
- behavior: if already indexed and not `force`/`reembed` → **instant re-attach**
  (`{ attached: true, rebuilt: false, files, repo }`). Otherwise starts a full index.
- background → returns a job (`job_id`, `status`, ...); poll `index_status`.

#### `refresh_repo`
- args: `{ repo?: string, path?: string, background?: bool=false }`
- incremental sync; background → job to poll. Reports progress phases incl. embedding.

#### `refresh_all`
- args: `{ background?: bool=false }` → refreshes every registered repo.

#### `index_status`
- args: `{ job_id?: string }` (omit → all jobs + overall summary)
- single job:
```jsonc
{
  "job_id": "…", "repo": "backend", "status": "running",   // queued|running|done|error
  "phase": "embedding", "done": 2048, "total": 3683, "queryable": true,
  "percent": 56, "eta_seconds": 43, "eta": "43s",
  "summary": "backend: embedding 56% (2048/3683) ~43s left · queryable now",
  "result": { "indexed": N, "reindexed": N, "deleted": N, "unchanged": N,
              "errors": N, "error_files": [ ... ] }   // present when done
}
```
- all form: `{ summary: "<one-line overall>", jobs: [ ... ], active: N, queryable: N }`
- **Hub polls this** (~1–2s) while a job is active to drive progress bars.
- `queryable: true` means lexical/graph/find_symbol already work (embeddings still
  filling in).

#### `remove_repo`
- args: `{ repo: string, keep_index?: bool=false }`
- default deletes the on-disk index; returns `{ removed, index_deleted, freed?, remaining: [names] }`.

#### `compare_refs`
- args: `{ ref_a, ref_b, repo?, path_filter?, include_symbols?: bool=true }`
- returns:
```jsonc
{
  "root": "...", "ref_a": "sit", "ref_b": "uat",
  "summary": { "files_changed": 39, "added": 2, "modified": 24, "deleted": 13,
               "insertions": 456, "deletions_lines": 2819,
               "files_with_symbol_changes": 10 },
  "files": [ { "path": "...", "status": "modified", "additions": 9, "deletions": 6 } ],
  "symbol_changes": [
    { "path": "...", "status": "modified",
      "added":    [ { "symbol": "Foo.bar", "kind": "method" } ],
      "removed":  [ ... ], "modified": [ ... ] }
  ]
}
```
- on bad input: `{ "error": "ref 'x' not found locally. Fetch it first ..." }`.

#### Discovery / query tools (also available, used as needed)
- `discover_repos(workspace_path)`, `index_workspace(workspace_path, background?, reindex_existing?)`
- `find_symbol`, `find_references`, `callers_of`, `callees_of`, `call_chain`,
  `impact_of_change`, `search_code`, `search_all`, `file_outline`, `read_range`,
  `repo_map`, `dependency_neighbors` — the hub can surface these in a "query" panel if
  desired, but they're primarily for the IDE/agent.

## Error handling conventions

- Tool payloads may include an `"error"` string instead of the success shape — the
  hub should check for `error` first and surface it with the accompanying `hint`.
- Repo not indexed / index missing → `error` with a "run index_repo" hint.
- Unknown repo name → `error` listing known repos.
- The engine **never aborts a whole index for one bad file**; check `result.errors`
  and `result.error_files` to show "N files skipped".

## Progress polling pattern (reference)

```
job = call index_repo(path, background=true)      // or refresh_repo
loop every 1–2s:
    st = call index_status(job.job_id)
    render st.summary  (percent, eta, phase, queryable)
    if st.status in (done, error): break
on done: call repo_status(repo) to refresh the card (stale=false, embeddings=100%)
```

## Concurrency notes for the hub

- Multiple `cc_serve` readers on one repo are safe (WAL). The hub's engine and the
  IDE's engine coexist.
- Writes (`cc_index`/`cc_refresh`/`index_repo`/`refresh_repo`) take a per-repo
  single-writer lock. If the hub triggers a refresh while another writer holds the
  lock, the engine returns a "another writer holds the lock" error — the hub should
  retry shortly or surface it.
- A refresh done by the hub is visible to the IDE's running server on its next query
  (no IDE restart needed).

## Reading git state directly (optional optimization)

The hub already reads git for its **watcher** (branch/commit/submodules). It may use
that directly for stale-detection instead of calling `repo_status`, but `repo_status`
is authoritative (it compares against what was *indexed*). Recommended: use the local
git read to *trigger* on change, then call `repo_status` to *confirm* stale before
acting.
