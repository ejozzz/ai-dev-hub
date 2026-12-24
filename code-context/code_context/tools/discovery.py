"""Discover indexable repositories within a workspace directory.

Strategy (in order):
  1. If the root itself is a git repo (has .git), it is a repo.
  2. Otherwise scan immediate + nested subdirectories for .git directories; each is
     a repo. Nested git repos below an already-found repo are skipped (the outer one
     wins) unless they are git submodule-style separate checkouts.
  3. If no git repos are found anywhere, treat any subdirectory (and the root) that
     contains indexable source files as a repo.

Returns candidate repo roots plus a quick count of indexable files, and whether each
already has an index.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..db import connection as db
from ..parsers.registry import lang_for_path

_SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv",
              "venv", ".code-context", ".mypy_cache", ".pytest_cache",
              "dist", "build", ".idea", ".vscode"}
_MAX_SCAN_DEPTH = 4


@dataclass
class RepoCandidate:
    root: Path
    kind: str                # 'git' | 'source'
    indexable_files: int
    already_indexed: bool


def _count_indexable(root: Path, limit: int = 5000) -> int:
    n = 0
    for p in _iter_source(root):
        n += 1
        if n >= limit:
            break
    return n


def _iter_source(root: Path, max_depth: int = _MAX_SCAN_DEPTH):
    def walk(d: Path, depth: int):
        if depth > max_depth:
            return
        try:
            entries = list(d.iterdir())
        except (OSError, PermissionError):
            return
        for e in entries:
            if e.is_dir():
                if e.name in _SKIP_DIRS:
                    continue
                yield from walk(e, depth + 1)
            elif lang_for_path(e.name) is not None:
                yield e
    yield from walk(root, 0)


def _find_git_repos(root: Path, max_depth: int = _MAX_SCAN_DEPTH) -> list[Path]:
    found: list[Path] = []

    def walk(d: Path, depth: int):
        if depth > max_depth:
            return
        if (d / ".git").exists():
            found.append(d)
            return  # don't descend into a found repo (nested repos are rare)
        try:
            entries = [e for e in d.iterdir() if e.is_dir()]
        except (OSError, PermissionError):
            return
        for e in entries:
            if e.name in _SKIP_DIRS:
                continue
            walk(e, depth + 1)

    walk(root, 0)
    return found


def discover_repos(workspace_root: Path) -> list[RepoCandidate]:
    root = Path(workspace_root).resolve()
    candidates: list[Path] = []
    kind = "git"

    if (root / ".git").exists():
        candidates = [root]
    else:
        git_repos = _find_git_repos(root)
        if git_repos:
            candidates = git_repos
        else:
            # source-based fallback: root and immediate children with source files
            kind = "source"
            source_roots: list[Path] = []
            if _count_indexable(root, limit=1) > 0:
                # if the root has loose source files, treat the root as one repo
                # only when it has no source-bearing subdirs to avoid double counting
                pass
            try:
                children = [c for c in root.iterdir() if c.is_dir() and c.name not in _SKIP_DIRS]
            except (OSError, PermissionError):
                children = []
            for c in children:
                if _count_indexable(c, limit=1) > 0:
                    source_roots.append(c)
            if not source_roots and _count_indexable(root, limit=1) > 0:
                source_roots = [root]
            candidates = source_roots

    out: list[RepoCandidate] = []
    seen: set[Path] = set()
    for c in candidates:
        c = c.resolve()
        if c in seen:
            continue
        seen.add(c)
        out.append(RepoCandidate(
            root=c,
            kind=kind,
            indexable_files=_count_indexable(c),
            already_indexed=db.db_path_for_repo(c).is_file(),
        ))
    out.sort(key=lambda r: str(r.root))
    return out
