# db-connector MCP Server

A Model Context Protocol (MCP) server that gives an AI agent **read-only** access to
**Oracle** and **MongoDB** databases. The intent is to let the agent justify source code
against the actual table/collection data: it can inspect schemas, describe tables or
collections, and run read-only queries, but it can **never** insert, update, delete, or
change anything.

---

## Three Read-Only Layers

Read-only safety is enforced in depth. All three layers should be in place for production use:

### Oracle
1. **Least-privilege database user.** Connect with an Oracle account that only has
   `CREATE SESSION` plus `SELECT` grants.
2. **Read-only transaction.** Every connection issues `SET TRANSACTION READ ONLY`
   immediately after connecting.
3. **In-code query guard.** `query_guard.assert_read_only()` strips comments, rejects
   multi-statement batches, requires `SELECT` or `WITH`, and rejects forbidden keywords.
   Results are row-capped (default 100, max 1000).

### MongoDB
1. **Least-privilege database user.** Connect with a user granted only `read` (on
   specific databases) or `readAnyDatabase`.
2. **Read-only driver API.** Only PyMongo read methods (`find`, `aggregate`,
   `count_documents`, `distinct`, `list_database_names`, `list_collection_names`) are
   ever called — no write, DDL, or arbitrary `command()` execution is exposed.
3. **In-code JSON query guard.** `query_guard.parse_and_validate_mongo_query()` parses
   Extended JSON, allows only `find`, `aggregate`, `count`, and `distinct`, and
   recursively rejects `$out`, `$merge`, `$where`, `$function`, and `$accumulator`
   anywhere in filters, projections, or pipelines (including nested `$lookup`,
   `$unionWith`, and `$facet` stages). Results are capped (default 100, max 1000) with
   a server-side `maxTimeMS` limit.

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

## Least-Privilege MongoDB User

```javascript
use app_db
db.createUser({
  user: "dbreader",
  pwd: "ChangeMeStrongPassword",
  roles: [{ role: "read", db: "app_db" }]
})
```

For cross-database read-only inspection, grant `readAnyDatabase` in `admin` instead.

---

## Available MCP Tools

| Tool | Purpose |
|------|---------|
| `db_save_connection` | Save/update a named Oracle or MongoDB connection (encrypted) and optionally auto-test |
| `db_list_connections` | List all saved connections (passwords & URIs masked) |
| `db_set_active_connection` | Switch the active connection by name |
| `db_remove_connection` | Remove a saved connection and close its session |
| `db_test_connection` | Test a saved or ad-hoc Oracle/MongoDB connection (version + latency) |
| `db_run_query` | Run a read-only Oracle SELECT/WITH query or MongoDB JSON query descriptor (capped) |
| `db_list_tables` | List Oracle tables (`ALL_TABLES`) or MongoDB collections |
| `db_describe_table` | Describe Oracle columns (`ALL_TAB_COLUMNS`) or infer MongoDB collection fields |
| `db_list_schemas` | List Oracle schemas (`ALL_USERS`) or MongoDB databases |

### MongoDB Query Examples (`db_run_query`)

Pass a JSON query descriptor as `sql` (supports MongoDB Extended JSON like `$oid` and `$date`):

```json
{"collection": "orders", "operation": "find", "filter": {"status": "OPEN"}, "projection": {"_id": 1, "total": 1}, "sort": {"created_at": -1}, "limit": 20}
```

```json
{"collection": "orders", "operation": "aggregate", "pipeline": [{"$match": {"status": "OPEN"}}, {"$group": {"_id": "$currency", "total": {"$sum": "$amount"}}}]}
```

```json
{"collection": "orders", "operation": "count", "filter": {"status": "OPEN"}}
```

```json
{"collection": "orders", "operation": "distinct", "field": "status"}
```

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
