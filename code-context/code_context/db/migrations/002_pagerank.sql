-- 002_pagerank.sql (Addendum A.1)
-- For databases created before pagerank_score existed. On fresh installs schema.sql
-- already includes the column, so these statements are guarded to be safe to skip.
-- The migration runner tolerates "duplicate column" errors for this idempotent step.
ALTER TABLE symbols ADD COLUMN pagerank_score REAL NOT NULL DEFAULT 0.0;
CREATE INDEX IF NOT EXISTS idx_symbols_pagerank ON symbols(pagerank_score);
