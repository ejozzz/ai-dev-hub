# AI Dev Hub — Data Model, Settings & Persistence

The hub keeps **minimal** state — the engine owns the real index + its own persisted
repo registry (`~/.code-context/registry.json`). The hub stores user preferences and
a thin mirror for UI convenience.

## Storage locations (per-OS)

Use `directories` crate conventions:

| Data | Windows | macOS | Linux |
|------|---------|-------|-------|
| Hub settings/state | `%APPDATA%\AIDevHub\` | `~/Library/Application Support/AIDevHub/` | `~/.config/ai-dev-hub/` |
| Hub logs | `…\AIDevHub\logs\` | `…/AIDevHub/logs/` | `…/ai-dev-hub/logs/` |

The engine's per-repo index stays at `<repo>/.code-context/` (unchanged, owned by the
engine). The engine's cross-restart repo registry stays at `~/.code-context/
registry.json` (owned by the engine). The hub reads the engine via MCP; it does not
manage those files directly.

## Files the hub owns

### `settings.json`
User preferences. Example:

```jsonc
{
  "schema_version": 1,
  "engine": {
    "mode": "installed",              // "installed" | "bundled"
    "cc_serve_path": "C:\\...\\.venv\\Scripts\\cc_serve.exe",
    "cc_index_path": "C:\\...\\.venv\\Scripts\\cc_index.exe",
    "cc_refresh_path": "C:\\...\\.venv\\Scripts\\cc_refresh.exe",
    "config_yaml_path": null          // optional custom engine config
  },
  "indexing": {
    "languages": ["python","javascript","typescript","java","csharp"],
    "embedder_device": "cpu"          // "cpu" | "cuda"
  },
  "autosync": {
    "global_enabled": true,
    "debounce_ms": 1500,
    "per_repo": { "backend": true, "frontend": false }   // overrides; default = global
  },
  "ui": { "theme": "system", "poll_interval_ms": 1500 },
  "gitlab": {
    "remember_token": false,          // opt-in only
    "url": "https://gitlab.example.com"
    // token NOT stored here unless remember_token=true -> then via OS keychain, not plaintext
  },
  "logging": { "level": "info" }
}
```

### `state.json`
Ephemeral UI mirror (rebuildable from the engine; cached for fast startup). Example:

```jsonc
{
  "repos": [
    { "name": "backend", "root": "C:\\...\\my-monorepo\\backend",
      "last_status": { "stale": false, "files": 4147, "embedding_percent": 100,
                        "current_branch": "main", "indexed_branch": "main" },
      "last_seen": 1699999999 }
  ],
  "last_engine_pid": 12345
}
```

> `state.json` is a cache, never the source of truth. On startup the hub reconciles it
> with `list_repos` / `repo_status` from the engine.

## In-memory state (Rust `state.rs`)

```rust
struct AppState {
    engine: EngineStatus,             // Stopped | Starting | Running{pid, since} | Error{msg}
    repos: HashMap<String, RepoView>, // keyed by repo name
    jobs: HashMap<String, JobView>,   // active index/refresh jobs (from index_status)
    settings: Settings,
    watcher: WatcherHandles,          // per-repo notify watchers
}

struct RepoView {
    name: String,
    root: PathBuf,
    indexed: bool,
    files: u32,
    embedding_percent: u8,
    git: GitView,                     // root + submodules branch/commit
    stale: Option<bool>,              // None = predates tracking
    stale_submodules: Vec<String>,
    autosync_effective: bool,
}

struct GitView {
    is_git: bool, current_branch: Option<String>, current_commit: Option<String>,
    indexed_branch: Option<String>, detached: bool,
    submodules: Vec<SubmoduleView>,
}
```

The UI receives these via Tauri events/commands as JSON (serde).

## Secret handling (GitLab token)

- **Default: do not store.** The config generator inserts a placeholder; the user
  pastes the token into their IDE config themselves.
- **If `remember_token` is opted in:** store the token in the **OS keychain**
  (Windows Credential Manager / macOS Keychain / Secret Service) via a crate like
  `keyring` — **never** in `settings.json` plaintext.
- Never log the token. Redact it if it ever appears in generated snippets shown in
  logs.

## Persistence rules

- Writes to `settings.json` are atomic (write temp → rename).
- `state.json` is written on change (debounced) and on shutdown; corruption tolerated
  (rebuild from engine).
- `schema_version` gates migrations; bump when the shape changes.
- Nothing in hub storage points into user source trees except recorded repo roots.

## Relationship to engine-owned data

| Data | Owner | Hub access |
|------|-------|-----------|
| Per-repo index (`.code-context/`) | Engine | read via MCP tools only |
| Engine repo registry (`~/.code-context/registry.json`) | Engine | indirectly (list_repos) |
| Indexed branch/commit (engine `meta`) | Engine | via `repo_status` |
| Hub settings/state | Hub | full |
| GitLab token | User / OS keychain | only if opted in |

The clean separation means: uninstalling the hub leaves indexes intact; wiping hub
settings never corrupts an index; the engine can be used without the hub at all.
