-- 001_init.sql
-- The authoritative fresh-install DDL lives in db/schema.sql and is applied by the
-- connection bootstrapper. This migration file is a marker so the migration runner
-- records schema_version=1 for freshly-created databases. It is intentionally a no-op
-- because schema.sql (idempotent, IF NOT EXISTS) already created the base tables.
SELECT 1;
