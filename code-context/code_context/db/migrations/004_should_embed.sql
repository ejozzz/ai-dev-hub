-- 004_should_embed.sql — batched/background embedding support.
-- Distinguishes chunks meant to be embedded (should_embed=1, pending until
-- is_embedded=1) from chunks kept only for lexical FTS (should_embed=0).
ALTER TABLE chunks ADD COLUMN should_embed INTEGER NOT NULL DEFAULT 1;
CREATE INDEX IF NOT EXISTS idx_chunks_pending ON chunks(should_embed, is_embedded);
