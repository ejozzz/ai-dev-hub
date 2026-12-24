"""Repo crawl: gitignore-aware, extension-filtered, size/binary guards (spec §2, A.6).

Yields eligible source files with their content hash and mtime.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

import pathspec

from ..parsers.registry import lang_for_path

logger = logging.getLogger(__name__)

_DEFAULT_IGNORE_DIRS = {
    # VCS / tooling
    ".git", ".hg", ".svn", "__pycache__", ".venv", "venv", ".code-context",
    ".mypy_cache", ".pytest_cache", ".idea", ".vscode", ".gradle",
    # JS/TS
    "node_modules", "dist", "build", "out", ".next", ".nuxt", "coverage",
    # Java / JVM build output
    "target", "bin",
    # C# / .NET build output
    "obj", "packages",
    # common generated-code dirs
    "generated", "gen",
}


def _gitignore_style() -> str:
    """Prefer the non-deprecated 'gitignore' pattern factory; fall back if absent."""
    try:
        from pathspec.patterns.gitwildmatch import GitWildMatchPattern  # noqa: F401
    except Exception:  # noqa: BLE001
        pass
    # 'gitignore' registered in newer pathspec; 'gitwildmatch' is the legacy alias.
    try:
        pathspec.PathSpec.from_lines("gitignore", [])
        return "gitignore"
    except (KeyError, ValueError, LookupError):
        return "gitwildmatch"


_GITIGNORE_STYLE = _gitignore_style()


@dataclass
class WalkedFile:
    rel_path: str          # posix, repo-relative
    abs_path: Path
    lang: str
    content_hash: str
    mtime: float
    size_bytes: int


@dataclass
class WalkStats:
    indexed_candidates: int = 0
    skipped_binary: int = 0
    skipped_large: int = 0
    skipped_ignored: int = 0


def sha1_bytes(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _load_gitignore(root: Path) -> pathspec.PathSpec | None:
    gi = root / ".gitignore"
    if not gi.is_file():
        return None
    try:
        lines = gi.read_text(encoding="utf-8", errors="ignore").splitlines()
        return pathspec.PathSpec.from_lines(_GITIGNORE_STYLE, lines)
    except OSError:
        return None


def _looks_binary(data: bytes) -> bool:
    head = data[:8192]
    if b"\x00" in head:
        return True
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def walk_repo(
    root: Path,
    *,
    languages: list[str] | None = None,
    extra_ignore: list[str] | None = None,
    max_file_bytes: int = 1_500_000,
    stats: WalkStats | None = None,
):
    """Yield WalkedFile for each eligible source file under *root*."""
    root = root.resolve()
    gitignore = _load_gitignore(root)
    extra_spec = (
        pathspec.PathSpec.from_lines(_GITIGNORE_STYLE, extra_ignore)
        if extra_ignore else None
    )
    lang_filter = set(languages) if languages else None
    stats = stats if stats is not None else WalkStats()

    for path in _iter_files(root):
        rel = path.relative_to(root).as_posix()

        if gitignore is not None and gitignore.match_file(rel):
            stats.skipped_ignored += 1
            continue
        if extra_spec is not None and extra_spec.match_file(rel):
            stats.skipped_ignored += 1
            continue

        lang = lang_for_path(path)
        if lang is None:
            continue
        if lang_filter is not None and lang not in lang_filter:
            continue

        try:
            st = path.stat()
        except OSError:
            continue
        if st.st_size > max_file_bytes:
            stats.skipped_large += 1
            logger.debug("skip large: %s (%d bytes)", rel, st.st_size)
            continue

        try:
            data = path.read_bytes()
        except OSError:
            continue
        if _looks_binary(data):
            stats.skipped_binary += 1
            logger.debug("skip binary/non-utf8: %s", rel)
            continue

        stats.indexed_candidates += 1
        yield WalkedFile(
            rel_path=rel,
            abs_path=path,
            lang=lang,
            content_hash=sha1_bytes(data),
            mtime=st.st_mtime,
            size_bytes=st.st_size,
        )


def _iter_files(root: Path):
    for p in root.rglob("*"):
        if p.is_dir():
            continue
        # skip if any path component is a default-ignored dir
        parts = set(p.relative_to(root).parts[:-1])
        if parts & _DEFAULT_IGNORE_DIRS:
            continue
        yield p
