-- Code Context System — fresh-install schema (migration 001_init).
-- Reconciled with Addendum A.1 (embedding single-source-of-truth) and A.2 (FTS5).
-- NOTE: the chunk_vec vec0 virtual table and chunk_fts are created in code
--       (connection.py) because vec0's dimension is templated from meta.embedder_dim
--       and FTS/vec extensions must be loaded first.

PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,          -- repo-relative, posix separators
  lang TEXT NOT NULL,                 -- 'python' | 'javascript' | ...
  size_bytes INTEGER,
  content_hash TEXT NOT NULL,         -- sha1 of file bytes
  mtime REAL,
  last_indexed REAL NOT NULL,
  is_deleted INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS symbols (
  id INTEGER PRIMARY KEY,
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  qualified_name TEXT NOT NULL,       -- pkg.module.Class.method
  kind TEXT NOT NULL,                 -- function|class|method|variable|interface|...
  line_start INTEGER NOT NULL,
  line_end INTEGER NOT NULL,
  col_start INTEGER, col_end INTEGER,
  signature TEXT,                     -- one-line signature text
  docstring TEXT,
  parent_id INTEGER REFERENCES symbols(id),
  content_hash TEXT NOT NULL,         -- hash of symbol's own text (for sync)
  pagerank_score REAL NOT NULL DEFAULT 0.0   -- reconciled from A.1 (was migration 002)
);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_qname ON symbols(qualified_name);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_symbols_pagerank ON symbols(pagerank_score);

CREATE TABLE IF NOT EXISTS edges (
  id INTEGER PRIMARY KEY,
  src_symbol_id INTEGER REFERENCES symbols(id) ON DELETE CASCADE,
  src_file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  dst_symbol_id INTEGER REFERENCES symbols(id) ON DELETE SET NULL,
  dst_file_id INTEGER REFERENCES files(id) ON DELETE CASCADE,
  kind TEXT NOT NULL                  -- 'calls'|'imports'|'inherits'|'references'|'defines'
);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src_symbol_id);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst_symbol_id);
CREATE INDEX IF NOT EXISTS idx_edges_src_file ON edges(src_file_id);
CREATE INDEX IF NOT EXISTS idx_edges_dst_file ON edges(dst_file_id);

-- HTTP endpoint harvest (migration 005): server routes + client calls for the
-- cross-stack HTTP bridge (F1). See migrations/005_http_endpoints.sql for details.
CREATE TABLE IF NOT EXISTS http_endpoints (
  id INTEGER PRIMARY KEY,
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  symbol_id INTEGER REFERENCES symbols(id) ON DELETE SET NULL,
  role TEXT NOT NULL,                 -- 'server' | 'client'
  verb TEXT NOT NULL,                 -- GET|POST|PUT|DELETE|PATCH|ANY
  raw_path TEXT NOT NULL,             -- path as written in source
  norm_path TEXT NOT NULL,            -- normalized path for matching
  line INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_http_file ON http_endpoints(file_id);
CREATE INDEX IF NOT EXISTS idx_http_symbol ON http_endpoints(symbol_id);
CREATE INDEX IF NOT EXISTS idx_http_role ON http_endpoints(role);
CREATE INDEX IF NOT EXISTS idx_http_norm ON http_endpoints(norm_path);

CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY,
  symbol_id INTEGER NOT NULL REFERENCES symbols(id) ON DELETE CASCADE,
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  chunk_index INTEGER NOT NULL,       -- 0=signature+doc, 1..n=body slices
  text TEXT NOT NULL,
  token_count INTEGER NOT NULL,
  should_embed INTEGER NOT NULL DEFAULT 1, -- 1 if this chunk is meant to be embedded
  is_embedded INTEGER NOT NULL DEFAULT 0   -- 1 if a row exists in chunk_vec (A.1)
);
CREATE INDEX IF NOT EXISTS idx_chunks_symbol ON chunks(symbol_id);
CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file_id);
-- NOTE: the idx_chunks_pending index (on should_embed) is created by migration 004,
-- not here, so that re-running this base schema over a pre-004 DB never references a
-- column that migrations have not added yet.

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
-- keys: schema_version, embedder_model, embedder_dim, index_built_at, repo_root_hash
