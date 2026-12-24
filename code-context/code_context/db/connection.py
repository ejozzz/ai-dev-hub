"""SQLite setup: pragmas, sqlite-vec loading, migration runner, vec table bootstrap.

Spec §4, §9; Addendum A.1 (vec dim templating), A.2 (FTS5), A.3 (dim guard),
A.5 (read-only server + busy_timeout).
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger(__name__)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_SCHEMA_PATH = Path(__file__).parent / "schema.sql"

DEFAULT_EMBED_DIM = 384  # all-MiniLM-L6-v2

# sqlite3.Connection does not allow arbitrary attributes, so we track vec
# availability per-connection in a side table keyed by id().
_VEC_AVAILABLE: dict[int, bool] = {}


def has_vec(conn: sqlite3.Connection) -> bool:
    """Whether the sqlite-vec extension loaded for this connection."""
    return _VEC_AVAILABLE.get(id(conn), False)


def _load_sqlite_vec(conn: sqlite3.Connection) -> bool:
    """Load the sqlite-vec extension. Returns True on success."""
    try:
        import sqlite_vec  # type: ignore
    except ImportError:
        logger.warning("sqlite-vec not installed; vector search unavailable.")
        return False
    try:
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        return True
    except (AttributeError, sqlite3.OperationalError) as exc:
        logger.warning("Could not load sqlite-vec extension: %s", exc)
        return False


def _apply_pragmas(conn: sqlite3.Connection, read_only: bool) -> None:
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")  # A.5
    if read_only:
        conn.execute("PRAGMA query_only=ON;")  # A.5: server never writes


def _current_schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute(
        "SELECT value FROM meta WHERE key='schema_version'"
    ).fetchone()
    if row is None:
        return 0
    try:
        return int(row[0])
    except (TypeError, ValueError):
        return 0


def _set_schema_version(conn: sqlite3.Connection, version: int) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(version),),
    )


_MIGRATION_RE = re.compile(r"^(\d+)_.*\.sql$")


def _discover_migrations() -> list[tuple[int, Path]]:
    out: list[tuple[int, Path]] = []
    if not _MIGRATIONS_DIR.is_dir():
        return out
    for p in sorted(_MIGRATIONS_DIR.iterdir()):
        m = _MIGRATION_RE.match(p.name)
        if m:
            out.append((int(m.group(1)), p))
    out.sort(key=lambda t: t[0])
    return out


def _bootstrap_schema(conn: sqlite3.Connection) -> None:
    """Apply the base schema for fresh DBs, statement-by-statement.

    The whole file is idempotent (IF NOT EXISTS). We execute each statement
    individually and tolerate 'no such column' / 'already exists' so that re-running
    the base schema over an OLDER DB (whose columns are added later by migrations)
    never aborts bootstrap before migrations get a chance to run.
    """
    sql = _SCHEMA_PATH.read_text(encoding="utf-8")
    for stmt in _split_sql_statements(sql):
        if not stmt.strip():
            continue
        try:
            conn.execute(stmt)
        except sqlite3.OperationalError as exc:
            msg = str(exc).lower()
            if "no such column" in msg or "already exists" in msg or "duplicate column" in msg:
                logger.debug("bootstrap: skipping statement (%s)", exc)
                continue
            raise
    conn.commit()


def _split_sql_statements(sql: str) -> list[str]:
    """Naive but sufficient split on ';' for our simple DDL (no procedural blocks)."""
    out: list[str] = []
    buf: list[str] = []
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        buf.append(line)
        if stripped.endswith(";"):
            out.append("\n".join(buf))
            buf = []
    if buf:
        out.append("\n".join(buf))
    return out


def _run_migrations(conn: sqlite3.Connection) -> None:
    current = _current_schema_version(conn)
    for version, path in _discover_migrations():
        if version <= current:
            continue
        sql = path.read_text(encoding="utf-8")
        try:
            conn.executescript("BEGIN;\n" + sql + "\nCOMMIT;")
        except sqlite3.OperationalError as exc:
            # Tolerate idempotent-but-already-applied statements (e.g. duplicate column
            # from 002 when schema.sql already added pagerank_score).
            msg = str(exc).lower()
            conn.rollback()
            if "duplicate column" in msg or "already exists" in msg:
                logger.debug("Migration %s: skipping already-applied step (%s)", version, exc)
            else:
                raise
        _set_schema_version(conn, version)
        conn.commit()
        logger.debug("Applied migration %s (%s)", version, path.name)


def _ensure_vec_table(conn: sqlite3.Connection, dim: int) -> None:
    """Create the chunk_vec vec0 table with the given embedding dimension (A.1)."""
    conn.execute(
        f"CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vec USING vec0("
        f"  embedding float32({dim})"
        f");"
    )


def get_embedder_dim(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT value FROM meta WHERE key='embedder_dim'").fetchone()
    if row is None:
        return None
    try:
        return int(row[0])
    except (TypeError, ValueError):
        return None


def db_path_for_repo(repo_root: Path) -> Path:
    """One DB per repo at <repo_root>/.code-context/index.db (A.7)."""
    return repo_root / ".code-context" / "index.db"


def connect(
    db_path: str | Path,
    *,
    read_only: bool = False,
    embed_dim: int = DEFAULT_EMBED_DIM,
    bootstrap: bool = True,
) -> sqlite3.Connection:
    """Open a connection, load extensions, apply pragmas, and (optionally) bootstrap.

    Args:
        db_path: path to the SQLite file.
        read_only: if True, apply query_only=ON (server connections).
        embed_dim: dimension for the vec0 table on fresh creation.
        bootstrap: run schema.sql + migrations + vec table creation. Skip for
            read-only connections to an existing DB (still loads the extension).
    """
    db_path = Path(db_path)
    if not read_only:
        db_path.parent.mkdir(parents=True, exist_ok=True)

    # autocommit mode (isolation_level=None): we manage transactions explicitly with
    # BEGIN/COMMIT. Prevents "cannot start a transaction within a transaction" from
    # Python's implicit BEGIN before DML.
    # check_same_thread=False: the MCP server may dispatch tool calls on different
    # threads. Read-only connections under WAL are safe to share; write paths hold
    # the single-writer file lock so cross-thread writes are still serialized.
    conn = sqlite3.connect(str(db_path), isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    vec_ok = _load_sqlite_vec(conn)
    _apply_pragmas(conn, read_only)

    if bootstrap and not read_only:
        _bootstrap_schema(conn)
        _run_migrations(conn)
        if vec_ok:
            existing = get_embedder_dim(conn)
            _ensure_vec_table(conn, existing or embed_dim)
        conn.commit()

    _VEC_AVAILABLE[id(conn)] = vec_ok
    return conn


def recreate_vec_table(conn: sqlite3.Connection, dim: int) -> None:
    """Drop and recreate chunk_vec with a new dimension (cc_index --reembed, A.3)."""
    conn.execute("DROP TABLE IF EXISTS chunk_vec;")
    _ensure_vec_table(conn, dim)
    conn.commit()


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def touch_index_built_at(conn: sqlite3.Connection) -> None:
    set_meta(conn, "index_built_at", str(time.time()))


def checkpoint_wal(conn: sqlite3.Connection) -> bool:
    """Fold the write-ahead log back into the main DB and truncate it (best-effort).

    In WAL mode SQLite writes to a side `-wal` file and only periodically folds it
    into the main `index.db`. After a full index that -wal can be gigabytes; if it is
    never checkpointed it (a) wastes disk and (b) leaves the index in a state where an
    unclean process exit can make the DB look empty on next open (the "index gone ->
    forced re-attach" failure). TRUNCATE checkpoints all frames and shrinks the -wal
    file to zero, making index.db self-contained.

    Best-effort: never raises. A read-only (query_only=ON) connection cannot checkpoint,
    and a busy DB may checkpoint partially — both are tolerated. Returns True if the
    checkpoint ran without error.
    """
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        return True
    except sqlite3.Error as exc:  # noqa: BLE001 — checkpoint must never break a run
        logger.debug("wal_checkpoint(TRUNCATE) skipped: %s", exc)
        return False
