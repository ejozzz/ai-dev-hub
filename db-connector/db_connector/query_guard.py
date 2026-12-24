"""In-code read-only query guard for the db-connector MCP Server.

This is the third read-only layer (after a least-privilege Oracle user and the
per-transaction ``SET TRANSACTION READ ONLY``). It statically inspects SQL text
and rejects anything that is not a single SELECT/WITH statement.
"""

import re

# Keywords that must never appear as a whole word in a read-only statement.
_FORBIDDEN_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "MERGE", "DROP", "ALTER", "CREATE",
    "TRUNCATE", "GRANT", "REVOKE", "CALL", "EXECUTE", "EXEC", "BEGIN",
    "DECLARE", "COMMIT", "ROLLBACK", "SAVEPOINT", "LOCK", "FLASHBACK",
    "PURGE", "COMMENT", "RENAME", "ANALYZE", "AUDIT", "INTO",
]

_FORBIDDEN_RE = re.compile(
    r"\b(" + "|".join(_FORBIDDEN_KEYWORDS) + r")\b",
    re.IGNORECASE,
)

_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_LINE_COMMENT_RE = re.compile(r"--[^\n]*")

_MIN_ROW_CAP = 1
_MAX_ROW_CAP = 1000
_DEFAULT_ROW_CAP = 100

_EXISTING_CAP_RE = re.compile(r"\b(FETCH\s+FIRST|ROWNUM|OFFSET)\b", re.IGNORECASE)


class QueryGuardError(Exception):
    """Raised when a SQL statement violates the read-only policy."""


def _strip_comments(sql: str) -> str:
    """Remove line (``--``) and block (``/* */``) comments from SQL text."""
    without_block = _BLOCK_COMMENT_RE.sub(" ", sql)
    without_line = _LINE_COMMENT_RE.sub("", without_block)
    return without_line


def assert_read_only(sql: str) -> None:
    """Validate that ``sql`` is a single read-only SELECT/WITH statement.

    Raises:
        QueryGuardError: if the statement is empty, is a multi-statement batch,
            does not begin with SELECT/WITH, or contains any forbidden keyword.
    """
    if sql is None or not sql.strip():
        raise QueryGuardError("Empty SQL statement is not allowed.")

    stripped = _strip_comments(sql)

    # Reject multiple statements (ignore an optional trailing semicolon).
    statements = [s for s in stripped.split(";") if s.strip()]
    if len(statements) > 1:
        raise QueryGuardError(
            "Multiple SQL statements are not allowed; only a single read-only query is permitted."
        )

    if not statements:
        raise QueryGuardError("Empty SQL statement is not allowed.")

    statement = statements[0].strip()
    upper = statement.upper()

    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise QueryGuardError(
            "Only read-only queries starting with SELECT or WITH are allowed."
        )

    match = _FORBIDDEN_RE.search(statement)
    if match:
        raise QueryGuardError(
            f"Forbidden keyword '{match.group(1).upper()}' detected; only read-only queries are allowed."
        )


def apply_row_cap(sql: str, limit: int = _DEFAULT_ROW_CAP) -> str:
    """Append an Oracle row cap to ``sql`` unless it already limits rows.

    The limit is clamped to [1, 1000]. If the comment-stripped SQL already uses
    ``FETCH FIRST``, ``ROWNUM`` or ``OFFSET``, the SQL is returned unchanged.
    """
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = _DEFAULT_ROW_CAP
    if limit < _MIN_ROW_CAP:
        limit = _MIN_ROW_CAP
    elif limit > _MAX_ROW_CAP:
        limit = _MAX_ROW_CAP

    stripped = _strip_comments(sql)
    if _EXISTING_CAP_RE.search(stripped):
        return sql

    capped = sql.rstrip()
    if capped.endswith(";"):
        capped = capped[:-1].rstrip()

    return f"{capped} FETCH FIRST {limit} ROWS ONLY"
