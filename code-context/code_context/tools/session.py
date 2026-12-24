"""Repo-root detection used by the multi-repo registry.

The single-repo ServerSession was superseded by tools.registry.RepoRegistry; only
the repo-root auto-detection helper remains.
"""

from __future__ import annotations

from pathlib import Path


def detect_repo_root(start: Path | None = None) -> Path:
    """Walk up looking for an existing .code-context/index.db, else a .git dir, else CWD."""
    cur = (start or Path.cwd()).resolve()
    for d in (cur, *cur.parents):
        if (d / ".code-context" / "index.db").is_file():
            return d
    for d in (cur, *cur.parents):
        if (d / ".git").exists():
            return d
    return cur
