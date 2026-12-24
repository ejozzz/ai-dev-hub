"""Local git metadata helpers (no network).

Reads the current branch and HEAD commit for a repo by parsing .git files first
(fast, no subprocess) and falling back to the `git` CLI. Everything degrades
gracefully: a non-git directory returns Nones, never raises.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SubmoduleInfo:
    path: str                          # repo-relative submodule path, e.g. "backend"
    branch: str | None = None
    commit: str | None = None
    detached: bool = False

    def short_commit(self) -> str | None:
        return self.commit[:12] if self.commit else None


@dataclass
class GitInfo:
    is_git: bool = False
    branch: str | None = None          # e.g. "dev", or None if detached
    commit: str | None = None          # full HEAD sha
    detached: bool = False
    submodules: list["SubmoduleInfo"] = field(default_factory=list)

    def short_commit(self) -> str | None:
        return self.commit[:12] if self.commit else None


def _find_git_dir(repo_root: Path) -> Path | None:
    """Return the .git directory (handles worktrees where .git is a file)."""
    g = repo_root / ".git"
    if g.is_dir():
        return g
    if g.is_file():
        # worktree/submodule: ".git" file contains "gitdir: <path>"
        try:
            text = g.read_text(encoding="utf-8", errors="ignore").strip()
            if text.startswith("gitdir:"):
                p = Path(text.split(":", 1)[1].strip())
                if not p.is_absolute():
                    p = (repo_root / p).resolve()
                return p if p.exists() else None
        except OSError:
            return None
    return None


def _read_from_files(repo_root: Path) -> GitInfo | None:
    git_dir = _find_git_dir(repo_root)
    if git_dir is None:
        return None
    head = git_dir / "HEAD"
    if not head.is_file():
        return GitInfo(is_git=True)
    try:
        content = head.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return GitInfo(is_git=True)

    if content.startswith("ref:"):
        ref = content.split(":", 1)[1].strip()          # e.g. refs/heads/dev
        branch = ref.rsplit("/", 1)[-1] if "/" in ref else ref
        commit = _resolve_ref(git_dir, ref)
        return GitInfo(is_git=True, branch=branch, commit=commit, detached=False)
    # detached HEAD: content is the commit sha
    return GitInfo(is_git=True, branch=None, commit=content or None, detached=True)


def _resolve_ref(git_dir: Path, ref: str) -> str | None:
    # loose ref file
    ref_file = git_dir / ref
    if ref_file.is_file():
        try:
            return ref_file.read_text(encoding="utf-8", errors="ignore").strip() or None
        except OSError:
            pass
    # packed-refs
    packed = git_dir / "packed-refs"
    if packed.is_file():
        try:
            for line in packed.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith(("#", "^")):
                    continue
                sha, _, name = line.partition(" ")
                if name.strip() == ref:
                    return sha.strip()
        except OSError:
            pass
    return None


def _read_from_cli(repo_root: Path) -> GitInfo | None:
    def run(args: list[str]) -> str | None:
        try:
            out = subprocess.run(
                ["git", "-C", str(repo_root), *args],
                capture_output=True, text=True, timeout=5,
            )
            if out.returncode == 0:
                return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
        return None

    inside = run(["rev-parse", "--is-inside-work-tree"])
    if inside != "true":
        return None
    commit = run(["rev-parse", "HEAD"])
    branch = run(["rev-parse", "--abbrev-ref", "HEAD"])
    detached = branch == "HEAD"
    return GitInfo(is_git=True, branch=None if detached else branch,
                   commit=commit, detached=detached)


_SUBMODULE_PATH_RE = re.compile(r"^\s*path\s*=\s*(.+?)\s*$", re.MULTILINE)


def _discover_submodule_paths(repo_root: Path) -> list[str]:
    """Read submodule paths from .gitmodules (repo-relative, posix). Empty if none."""
    gm = repo_root / ".gitmodules"
    if not gm.is_file():
        return []
    try:
        text = gm.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    paths = [m.group(1).replace("\\", "/").strip() for m in _SUBMODULE_PATH_RE.finditer(text)]
    # keep only ones that actually exist on disk
    return [p for p in paths if (repo_root / p).exists()]


def _submodule_info(repo_root: Path, sub_path: str) -> SubmoduleInfo:
    gi = get_git_info(repo_root / sub_path, include_submodules=False)
    return SubmoduleInfo(path=sub_path, branch=gi.branch, commit=gi.commit,
                         detached=gi.detached)


def get_git_info(repo_root: Path, *, include_submodules: bool = True) -> GitInfo:
    """Best-effort current branch + commit (+ submodules). Never raises.

    include_submodules: also read each submodule's branch/commit (from .gitmodules),
    so callers can detect a branch change inside a submodule (e.g. backend/frontend).
    """
    repo_root = Path(repo_root)
    info = _read_from_files(repo_root)
    if not (info is not None and (info.commit or info.branch)):
        cli = _read_from_cli(repo_root)
        if cli is not None:
            info = cli
    if info is None:
        info = GitInfo(is_git=False)

    if include_submodules and info.is_git:
        for sub_path in _discover_submodule_paths(repo_root):
            info.submodules.append(_submodule_info(repo_root, sub_path))
    return info
