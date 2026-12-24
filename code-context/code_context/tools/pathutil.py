"""Smart path resolution for path-based tools.

Users rarely type the exact repo-relative path. These helpers accept an exact
path, a path suffix (e.g. `indexing/sync.py`), or a bare basename (`sync.py`) and
resolve it against the indexed files, disambiguating when several match.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass
class PathResolution:
    exact: str | None                  # the single resolved repo-relative path, if unambiguous
    candidates: list[str]              # all matching paths (len 0 = none, >1 = ambiguous)

    @property
    def ok(self) -> bool:
        return self.exact is not None


def _normalize(p: str) -> str:
    return p.replace("\\", "/").strip().lstrip("./")


def resolve_path(conn: sqlite3.Connection, query_path: str) -> PathResolution:
    """Resolve a user-supplied path against indexed files.

    Matching order (first tier that yields results wins):
      1. exact repo-relative match
      2. suffix match (stored path ends with '/' + query, or == query)
      3. basename match (final path component equals the query's basename)
    """
    q = _normalize(query_path)
    if not q:
        return PathResolution(None, [])

    all_paths = [r["path"] for r in conn.execute(
        "SELECT path FROM files WHERE is_deleted=0")]
    path_set = set(all_paths)

    # 1. exact
    if q in path_set:
        return PathResolution(q, [q])

    # 2. suffix match
    suffix_hits = [p for p in all_paths if p == q or p.endswith("/" + q)]
    if len(suffix_hits) == 1:
        return PathResolution(suffix_hits[0], suffix_hits)
    if len(suffix_hits) > 1:
        return PathResolution(None, sorted(suffix_hits))

    # 3. basename match
    base = q.rsplit("/", 1)[-1]
    base_hits = [p for p in all_paths if p.rsplit("/", 1)[-1] == base]
    if len(base_hits) == 1:
        return PathResolution(base_hits[0], base_hits)
    if len(base_hits) > 1:
        return PathResolution(None, sorted(base_hits))

    return PathResolution(None, [])


def resolution_error(query_path: str, res: PathResolution) -> dict:
    """Build a helpful error payload for an unresolved/ambiguous path."""
    if not res.candidates:
        return {
            "error": f"no indexed file matches '{query_path}'",
            "hint": "Use repo_map or find_symbol to discover exact paths.",
        }
    return {
        "error": f"'{query_path}' is ambiguous ({len(res.candidates)} matches)",
        "candidates": res.candidates[:20],
        "hint": "Pass a longer path suffix to disambiguate.",
    }
