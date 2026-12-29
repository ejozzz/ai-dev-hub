"""In-code read-only query guard for the db-connector MCP Server.

For Oracle SQL, this is the third read-only layer (after a least-privilege user
and per-transaction ``SET TRANSACTION READ ONLY``). It statically inspects SQL
text and rejects anything that is not a single SELECT/WITH statement.

For MongoDB JSON queries, it parses Extended JSON and strictly allows only
``find``, ``aggregate``, ``count``, and ``distinct``, while recursively
rejecting write/code-execution operators (``$out``, ``$merge``, ``$where``,
``$function``, ``$accumulator``).
"""

import json
import re
from typing import Any, Dict

try:
    from bson import json_util as _bson_json_util
except ImportError:  # pragma: no cover - bson ships with pymongo
    _bson_json_util = None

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

_MONGO_ALLOWED_OPS = {"find", "aggregate", "count", "distinct"}
_MONGO_FORBIDDEN_KEYS = {"$out", "$merge", "$where", "$function", "$accumulator"}


class QueryGuardError(Exception):
    """Raised when a query violates the read-only policy."""


def _clamp_limit(limit: Any, fallback: int = _DEFAULT_ROW_CAP) -> int:
    try:
        val = int(limit)
    except (TypeError, ValueError):
        val = fallback
    if val < _MIN_ROW_CAP:
        return _MIN_ROW_CAP
    if val > _MAX_ROW_CAP:
        return _MAX_ROW_CAP
    return val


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
    limit = _clamp_limit(limit, _DEFAULT_ROW_CAP)

    stripped = _strip_comments(sql)
    if _EXISTING_CAP_RE.search(stripped):
        return sql

    capped = sql.rstrip()
    if capped.endswith(";"):
        capped = capped[:-1].rstrip()

    return f"{capped} FETCH FIRST {limit} ROWS ONLY"


def _assert_no_forbidden_mongo_keys(obj: Any) -> None:
    """Recursively reject forbidden MongoDB operators/stages in dicts and lists."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in _MONGO_FORBIDDEN_KEYS:
                raise QueryGuardError(
                    f"Forbidden MongoDB operator/stage '{key}' detected; only read-only queries are allowed."
                )
            _assert_no_forbidden_mongo_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_forbidden_mongo_keys(item)


def _validate_mongo_sort(sort_spec: Any) -> Any:
    """Validate MongoDB sort specification (dict or list of [field, 1|-1])."""
    if sort_spec is None:
        return None
    if isinstance(sort_spec, dict):
        items = []
        for field, direction in sort_spec.items():
            if not isinstance(field, str) or not field.strip():
                raise QueryGuardError("MongoDB sort field names must be non-empty strings.")
            if direction not in (1, -1) or isinstance(direction, bool):
                raise QueryGuardError(
                    f"MongoDB sort direction for '{field}' must be 1 or -1."
                )
            items.append((field, int(direction)))
        return items
    if isinstance(sort_spec, list):
        items = []
        for entry in sort_spec:
            if (
                not isinstance(entry, (list, tuple))
                or len(entry) != 2
                or not isinstance(entry[0], str)
                or not entry[0].strip()
                or entry[1] not in (1, -1)
                or isinstance(entry[1], bool)
            ):
                raise QueryGuardError(
                    "MongoDB sort list entries must be [field, 1|-1] pairs."
                )
            items.append((entry[0], int(entry[1])))
        return items
    raise QueryGuardError("MongoDB 'sort' must be an object or list of [field, 1|-1] pairs.")


def parse_and_validate_mongo_query(
    raw_query: str,
    default_limit: int = _DEFAULT_ROW_CAP,
) -> Dict[str, Any]:
    """Parse and validate a read-only MongoDB JSON query descriptor.

    Expected JSON object shape::

        {
          "collection": "orders",
          "database": "app",          # optional; falls back to connection default
          "operation": "find",        # find | aggregate | count | distinct
          "filter": {"status": "OPEN"},
          "projection": {"_id": 1},   # find only (optional)
          "sort": {"created_at": -1}, # find only (optional)
          "skip": 0,                  # find only (optional)
          "pipeline": [...],          # aggregate only (required)
          "field": "status",          # distinct only (required)
          "limit": 100                # optional; clamped to [1, 1000]
        }
    """
    if raw_query is None or not raw_query.strip():
        raise QueryGuardError("Empty MongoDB query is not allowed.")

    try:
        if _bson_json_util is not None:
            parsed = _bson_json_util.loads(raw_query)
        else:
            parsed = json.loads(raw_query)
    except (ValueError, TypeError) as e:
        raise QueryGuardError(f"Invalid MongoDB JSON query: {e}") from e

    if not isinstance(parsed, dict):
        raise QueryGuardError("MongoDB query must be a JSON object.")

    collection = parsed.get("collection")
    if not isinstance(collection, str) or not collection.strip():
        raise QueryGuardError("MongoDB query requires a non-empty 'collection' string.")
    collection = collection.strip()

    database = parsed.get("database")
    if database is not None:
        if not isinstance(database, str):
            raise QueryGuardError("MongoDB query 'database' must be a string.")
        database = database.strip() or None

    raw_op = parsed.get("operation", "find")
    if not isinstance(raw_op, str):
        raise QueryGuardError("MongoDB query 'operation' must be a string.")
    operation = raw_op.strip().lower()
    if operation not in _MONGO_ALLOWED_OPS:
        raise QueryGuardError(
            f"Unsupported MongoDB operation '{raw_op}'. Allowed operations: "
            + ", ".join(sorted(_MONGO_ALLOWED_OPS))
            + "."
        )

    fallback_limit = _clamp_limit(default_limit, _DEFAULT_ROW_CAP)
    limit = _clamp_limit(parsed.get("limit", fallback_limit), fallback_limit)

    result: Dict[str, Any] = {
        "collection": collection,
        "database": database,
        "operation": operation,
        "limit": limit,
    }

    if operation == "find":
        query_filter = parsed.get("filter", {})
        if query_filter is None:
            query_filter = {}
        if not isinstance(query_filter, dict):
            raise QueryGuardError("MongoDB 'filter' must be a JSON object.")
        _assert_no_forbidden_mongo_keys(query_filter)

        projection = parsed.get("projection")
        if projection is not None:
            if not isinstance(projection, dict):
                raise QueryGuardError("MongoDB 'projection' must be a JSON object.")
            _assert_no_forbidden_mongo_keys(projection)

        skip = parsed.get("skip", 0)
        if skip is None:
            skip = 0
        if isinstance(skip, bool) or not isinstance(skip, int) or skip < 0:
            raise QueryGuardError("MongoDB 'skip' must be a non-negative integer.")

        sort_spec = _validate_mongo_sort(parsed.get("sort"))
        result["filter"] = query_filter
        result["projection"] = projection
        result["skip"] = skip
        result["sort"] = sort_spec

    elif operation == "aggregate":
        pipeline = parsed.get("pipeline")
        if not isinstance(pipeline, list):
            raise QueryGuardError("MongoDB 'aggregate' requires a 'pipeline' array.")
        for idx, stage in enumerate(pipeline):
            if not isinstance(stage, dict) or not stage:
                raise QueryGuardError(
                    f"MongoDB aggregate pipeline stage {idx} must be a non-empty object."
                )
            for key in stage.keys():
                if not isinstance(key, str) or not key.startswith("$"):
                    raise QueryGuardError(
                        f"MongoDB aggregate pipeline stage {idx} key '{key}' must start with '$'."
                    )
        _assert_no_forbidden_mongo_keys(pipeline)
        result["pipeline"] = pipeline

    elif operation == "count":
        query_filter = parsed.get("filter", {})
        if query_filter is None:
            query_filter = {}
        if not isinstance(query_filter, dict):
            raise QueryGuardError("MongoDB 'filter' must be a JSON object.")
        _assert_no_forbidden_mongo_keys(query_filter)
        result["filter"] = query_filter

    elif operation == "distinct":
        field = parsed.get("field")
        if not isinstance(field, str) or not field.strip():
            raise QueryGuardError("MongoDB 'distinct' requires a non-empty 'field' string.")
        query_filter = parsed.get("filter", {})
        if query_filter is None:
            query_filter = {}
        if not isinstance(query_filter, dict):
            raise QueryGuardError("MongoDB 'filter' must be a JSON object.")
        _assert_no_forbidden_mongo_keys(query_filter)
        result["field"] = field.strip()
        result["filter"] = query_filter

    return result
