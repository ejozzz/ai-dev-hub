# db-connector MCP Server

A Model Context Protocol (MCP) server that gives an AI agent **read-only** access to an
**Oracle** database. The intent is to let the agent justify source code against the actual
table data: it can inspect schemas, describe tables, and run `SELECT` queries, but it can
**never** insert, update, delete, or change anything.

---

## Three Read-Only Layers

Read-only safety is enforced in depth. All three layers must be in place for production use:

1. **Least-privilege database user.** Connect with an Oracle account that only has
   `CREATE SESSION` plus `SELECT` grants. Even if everything else failed, the account
   simply cannot write. See the SQL below.
2. **Read-only transaction.** Every connection issues `SET TRANSACTION READ ONLY`
   immediately after connecting, so the Oracle session itself refuses writes.
3. **In-code query guard.** Before any SQL is sent, `query_guard.assert_read_only()`
   strips comments, rejects multi-statement batches, requires the statement to start with
   `SELECT` or `WITH`, and rejects any forbidden keyword (INSERT, UPDATE, DELETE, MERGE,
   DROP, ALTER, CREATE, TRUNCATE, GRANT, REVOKE, CALL, EXECUTE, EXEC, BEGIN, DECLARE,
   COMMIT, ROLLBACK, SAVEPOINT, LOCK, FLASHBACK, PURGE, COMMENT, RENAME, ANALYZE, AUDIT,
   INTO). Results are also row-capped (default 100, max 1000).

---

## Least-Privilege Oracle User

Create a dedicated read-only account. Replace placeholders with your own values.

```sql
-- Create a read-only user (CDB common user shown with the c## prefix; use a plain
-- name inside a PDB).
CREATE USER c##dbreader IDENTIFIED BY "ChangeMeStrongPassword";

-- Allow the user to log in.
GRANT CREATE SESSION TO c##dbreader;

-- Option A: broad read access across all schemas (convenient, still read-only).
GRANT SELECT ANY TABLE TO c##dbreader;

-- Option B (preferred, tighter): grant SELECT only on the specific tables/schemas needed.
GRANT SELECT ON app_schema.customers TO c##dbreader;
GRANT SELECT ON app_schema.orders    TO c##dbreader;
```

No write, DDL, or DCL privileges are granted, so the account cannot modify data even if a
query somehow slipped past the other layers.

---

## Available MCP Tools

| Tool | Purpose |
|------|---------|
| `db_save_connection` | Save/update a named connection (encrypted) and optionally auto-test |
| `db_list_connections` | List all saved connections (passwords masked) |
| `db_set_active_connection` | Switch the active connection by name |
| `db_remove_connection` | Remove a saved connection and close its session |
| `db_test_connection` | Test a saved or ad-hoc connection (version + latency) |
| `db_run_query` | Run a single read-only SELECT/WITH query (row-capped) |
| `db_list_tables` | List tables via `ALL_TABLES` (optional owner filter) |
| `db_describe_table` | Describe columns via `ALL_TAB_COLUMNS` |
| `db_list_schemas` | List schemas via `ALL_USERS` |

---

## In-Chat Named-Connection Workflow

You can drive everything in plain English:

### 1. Save and connect
> *"Save my Oracle connection: host `10.0.0.5`, service `XEPDB1`, user `c##dbreader`,
> password `...`, name it `prod`. Test it now."*

The agent calls `db_save_connection(...)`, which stores the encrypted credentials, runs a
connection test, and marks `prod` active.

### 2. Explore the schema
> *"List the tables in the `APP_SCHEMA` schema and describe the `ORDERS` table."*

The agent calls `db_list_tables(owner="APP_SCHEMA")` and `db_describe_table(table="ORDERS", owner="APP_SCHEMA")`.

### 3. Justify code against data
> *"Show me the first 20 rows of `ORDERS` where `status = 'OPEN'`."*

The agent calls `db_run_query(sql="SELECT * FROM app_schema.orders WHERE status = 'OPEN'", limit=20)`.
A `DROP`, `UPDATE`, or multi-statement attempt would be rejected by the in-code guard.

### 4. Switch between databases
> *"Switch the active connection to `dev`."*

The agent calls `db_set_active_connection(name="dev")`.

---

## Credential Storage

Named connections are stored at `~/.db_connector/connections.json` (override with the
`DB_CONNECTOR_CONFIG_DIR` environment variable). The password is encrypted with Fernet
(AES-128-CBC + HMAC-SHA256) using a local machine key at `~/.db_connector/.secret.key`.
Plaintext passwords are never written to disk.

---

## Local Development & Testing

```bash
# Create the virtual environment with Python 3.12 and install deps
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt pytest

# Run the tests
.venv\Scripts\python.exe -m pytest -v
```

Oracle access uses python-oracledb in THIN mode, so no Oracle Instant Client is required.
