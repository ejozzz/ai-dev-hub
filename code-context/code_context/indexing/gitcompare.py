"""Local git ref comparison (no network).

Compares two refs (branches/tags/commits, e.g. uat vs sit) using the local `git`
CLI against refs already present on disk. Produces file-level changes and, layered
on top (see symbol_diff), symbol-level changes. Everything is best-effort and never
raises for expected conditions (unknown ref, not a git repo).
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class FileChange:
    path: str
    status: str            # 'added' | 'modified' | 'deleted' | 'renamed'
    old_path: str | None = None   # for renames
    additions: int = 0
    deletions: int = 0


@dataclass
class CompareResult:
    ok: bool = True
    error: str | None = None
    ref_a: str = ""
    ref_b: str = ""
    files: list[FileChange] = field(default_factory=list)

    def summary_counts(self) -> dict:
        c = {"added": 0, "modified": 0, "deleted": 0, "renamed": 0}
        add = dele = 0
        for f in self.files:
            c[f.status] = c.get(f.status, 0) + 1
            add += f.additions
            dele += f.deletions
        return {"files_changed": len(self.files), **c,
                "insertions": add, "deletions_lines": dele}


_STATUS_MAP = {"A": "added", "M": "modified", "D": "deleted", "R": "renamed",
               "C": "added", "T": "modified"}


def _git(repo_root: Path, args: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run(["git", "-C", str(repo_root), *args],
                           capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)


def _ref_exists(repo_root: Path, ref: str) -> bool:
    rc, _, _ = _git(repo_root, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
    return rc == 0


def compare_refs(repo_root: Path, ref_a: str, ref_b: str,
                 path_filter: str | None = None) -> CompareResult:
    """File-level diff of ref_a -> ref_b (what ref_b has that ref_a doesn't).

    Uses the three-dot form's two-dot semantics: `git diff ref_a ref_b` shows the
    net difference between the two trees. Refs must exist locally (already fetched).
    """
    repo_root = Path(repo_root)
    res = CompareResult(ref_a=ref_a, ref_b=ref_b)

    rc, _, _ = _git(repo_root, ["rev-parse", "--is-inside-work-tree"])
    if rc != 0:
        res.ok = False
        res.error = f"{repo_root} is not a git repository"
        return res

    for ref in (ref_a, ref_b):
        if not _ref_exists(repo_root, ref):
            res.ok = False
            res.error = (f"ref '{ref}' not found locally. Fetch it first "
                         f"(e.g. git fetch), then retry.")
            return res

    # name-status (with rename detection) for change types + paths
    args = ["diff", "--name-status", "-M", f"{ref_a}", f"{ref_b}"]
    if path_filter:
        args += ["--", path_filter]
    rc, out, err = _git(repo_root, args)
    if rc != 0:
        res.ok = False
        res.error = err.strip() or "git diff failed"
        return res

    changes: dict[str, FileChange] = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0]
        letter = code[0]
        status = _STATUS_MAP.get(letter, "modified")
        if letter == "R" and len(parts) >= 3:
            old_path, new_path = parts[1], parts[2]
            changes[new_path] = FileChange(path=new_path, status="renamed",
                                           old_path=old_path)
        else:
            path = parts[-1]
            changes[path] = FileChange(path=path, status=status)

    # numstat for +/- line counts
    args = ["diff", "--numstat", "-M", f"{ref_a}", f"{ref_b}"]
    if path_filter:
        args += ["--", path_filter]
    rc, out, _ = _git(repo_root, args)
    if rc == 0:
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            add_s, del_s, path = parts[0], parts[1], parts[-1]
            fc = changes.get(path)
            if fc is None and " => " in path:
                # rename path form "old => new" — match by new path already stored
                continue
            if fc is not None:
                fc.additions = int(add_s) if add_s.isdigit() else 0
                fc.deletions = int(del_s) if del_s.isdigit() else 0

    res.files = sorted(changes.values(), key=lambda f: f.path)
    return res


def show_file_at_ref(repo_root: Path, ref: str, path: str) -> bytes | None:
    """Return the bytes of `path` at `ref`, or None if it doesn't exist there."""
    try:
        p = subprocess.run(["git", "-C", str(repo_root), "show", f"{ref}:{path}"],
                           capture_output=True, timeout=30)
        if p.returncode == 0:
            return p.stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return None
