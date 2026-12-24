-- Migration 005: HTTP endpoint harvest table for the cross-stack HTTP bridge (F1).
--
-- Stores HTTP routes (server side, e.g. Java @PostMapping) and HTTP client calls
-- (frontend side, e.g. C# PostRequest / JS axios) harvested during indexing. Each
-- row is anchored to the enclosing symbol (the handler method or the calling method)
-- so trace_http_bridge can link a client call in one repo to a server route in
-- another by matching normalized verb + path -- WITHOUT persisting cross-repo edges.
--
-- role:   'server' (route definition) | 'client' (outbound HTTP call)
-- verb:   GET|POST|PUT|DELETE|PATCH|ANY (uppercased; ANY = verb unknown/wildcard)
-- raw_path:  path exactly as written in source (for display/debug)
-- norm_path: normalized path for matching (host stripped, /api optional, params -> *)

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
