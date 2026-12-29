# code-context

A local, free/open-source **MCP code-intelligence server**. It indexes a codebase
(tree-sitter parsers → SQLite symbols/edges/chunks + sqlite-vec vectors + FTS5 lexical
index + a NetworkX graph) and exposes symbol lookup, graph queries, and hybrid search
to any MCP client over stdio.

Built to the spec in `../codeindexer.md` (base + Addendum A v1.1).

## Install

```bash
py -3.12 -m venv .venv
.venv\Scripts\activate          # Windows
pip install -e .
```

## Usage

```bash
cc_index                 # full index of the repo(s) in config.yaml
cc_index --install-hooks # also install the git post-commit hook
cc_refresh               # incremental sync of changed files
cc_serve                 # start the MCP server (stdio) for the active repo
cc_serve --watch         # also run the watchdog auto-sync daemon
```

Each repo gets its own DB at `<repo_root>/.code-context/index.db`.

## Languages

Python (`.py`, `.pyi`), JavaScript/TypeScript (`.js`, `.jsx`, `.mjs`, `.cjs`, `.ts`,
`.tsx`, `.mts`, `.cts`), Java (`.java`), C# (`.cs`), Go (`.go`), Rust (`.rs`),
Kotlin (`.kt`, `.kts`), PHP (`.php`), Ruby (`.rb`, `.rake`, `.gemspec`), C/C++
(`.c`, `.h`, `.cpp`, `.cc`, `.cxx`, `.hpp`, `.hh`, `.hxx`), Dart (`.dart`), SQL
(`.sql`), UI views/templates (`.cshtml`, `.razor`, `.vue`, `.html`, `.htm`), and
docs (`.md`, `.markdown`, `.txt`). Configure the active set via `languages` in
`config.yaml`.

## Indexing performance

Indexing is **lexical-first**: symbols, the call graph, and text (FTS) search are
built first, so a repo becomes queryable within seconds-to-minutes. Semantic
embeddings are then computed in a **single batched pass** (much faster on CPU than
per-file) — via a background job when indexing through the MCP tools.

`index_status` returns a human-readable `summary` per active job with **percent, a
live ETA, and a `queryable now` flag**, e.g.:

```
backend: embedding 56% (2048/3683) ~43s left · queryable now
```

A repo answers `find_symbol` / graph / lexical `search_code` as soon as it's
`queryable`; semantic search sharpens as the `embedding` phase completes. To bound
the embedding tail on large repos, each symbol is represented by a single combined
embedding (signature + doc + body preview); only large symbols get extra body chunks
embedded. All chunks are still stored for lexical search.

## MCP tools

Query: `list_repos`, `find_symbol`, `find_references`, `callers_of`, `callees_of`,
`call_chain`, `impact_of_change`, `trace_http_bridge`, `trace_full_flow`, `entity_graph`,
`search_code`, `search_all`, `file_outline`, `read_range`, `repo_map`, `dependency_neighbors`.

Indexing (on demand): `discover_repos`, `index_repo`, `index_workspace`,
`refresh_repo`, `refresh_all`, `index_status`, `remove_repo`, `ingest_docs`,
`ingest_db`, `refresh_db`, `set_db_credentials`.

Path-based tools (`file_outline`, `read_range`, `dependency_neighbors`) accept an
exact path, a path suffix, or a bare basename and resolve it against the index.

## Index on demand (no CLI needed)

Drop the server into a workspace and index everything through MCP tools — no prior
`cc_index` run required. Newly-indexed repos register live, so you can query them
immediately without restarting the server.

```jsonc
// 1. see what repos exist under a workspace
{ "tool": "discover_repos", "workspace_path": "/path/to/workspace" }

// 2. index them all (background by default; skips already-indexed repos)
{ "tool": "index_workspace", "workspace_path": "/path/to/workspace" }

// 3. watch progress (omit job_id to list all jobs)
{ "tool": "index_status" }

// 4. once jobs are "done", query across everything
{ "tool": "search_all", "query": "user login authentication" }
```

Other indexing tools: `index_repo(path, background?, reembed?)` for a single repo,
and `refresh_repo(repo|path, background?)` for a fast incremental re-sync. Jobs run
under the per-repo single-writer lock, so concurrent indexing of different repos is
safe. The `cc_index` CLI still works for scripted/CI indexing.

### Picking up latest code

After pulling/editing code, re-sync the index — only changed files are re-processed:

```jsonc
{ "tool": "refresh_repo", "repo": "backend" }   // one repo
{ "tool": "refresh_all" }                        // every registered repo
```

`refresh_repo` detects changes by content hash (so it also catches uncommitted
edits), re-resolves edges for changed files and their importers, and rebuilds the
graph. A no-op refresh returns almost instantly without loading the embedder.

### Removing a repo

`remove_repo(repo)` deletes the repo's on-disk `.code-context` index to reclaim
storage (this is the default) and unregisters it from the server. The source tree is
never touched, and the deletion is confined to the repo's own `.code-context` folder.
Pass `keep_index=true` to only unregister while leaving the index on disk.

```jsonc
{ "tool": "remove_repo", "repo": "frontend" }            // deletes index, frees space
{ "tool": "remove_repo", "repo": "frontend", "keep_index": true }  // just unregister
```

## Multi-repo

Index each repo once, then serve them together:

```bash
cc_index --repo ./backend
cc_index --repo ./frontend
cc_serve --repo ./backend --repo ./frontend
```

Every tool takes an optional `repo` argument (repo name or path). With a single
indexed repo it is inferred. `list_repos` shows what is available.

### Cross-repo search

For questions that span repos (e.g. a login endpoint in the backend and its caller
in the frontend), use `search_all`, or pass `repo="*"` to `search_code`:

```jsonc
// search_all
{ "query": "user login authentication" }
// or search_code across all repos
{ "query": "login endpoint", "repo": "*" }
```

Results are merged, ranked, and each tagged with its `repo`. A `repos_searched`
list reports which repos were queried; a per-repo `errors` list isolates any that
failed without dropping the rest.

## Document and DB Ingestion

### Document Ingestion (`ingest_docs`)

Ingest requirement/specification documents (Word `.docx`/`.doc`, PDF `.pdf`, markdown `.md`, text `.txt`) into an isolated doc repo:

```jsonc
{
  "tool": "ingest_docs",
  "source_path": "D:/path/to/business-docs",
  "repo_name": "app-docs",       // optional: defaults to <folder_name>-docs
  "target_dir": null,             // optional: defaults to ~/.code-context/docs/<repo_name>
  "background": false             // optional: default false (synchronous)
}
```

This extracts text/structure into clean markdown (preserving headings, lists, and tables), copies existing markdown and text files, stages them into an isolated doc repo, and indexes it. Document indexes remain isolated from source code indexes, preventing cross-repo cache invalidation. Query the documents with `search_code(repo="app-docs", ...)` or cross-repo with `search_all`.

*Note:* `.docx` conversion uses Python stdlib with zero third-party dependencies. For PDF extraction, install optional dependency `pip install code-context[docs]` (`pdfminer.six`).

## Layout

See `code_context/` — `db/`, `parsers/`, `indexing/`, `graph/`, `retrieval/`,
`repomap/`, `tools/`, `scripts/`.

## License

MIT. All dependencies are free/OSS (see `codeindexer.md` Addendum A.10).
