"""Install a git post-commit hook that runs cc_refresh in the background (A.5).

Safety:
- if no post-commit hook exists -> write ours
- if one exists and is cc-managed (marker) -> overwrite
- if one exists and is NOT ours -> append our line if marker absent, else leave alone
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

_MARKER = "# cc-managed"
_HOOK_BODY = f"""#!/bin/sh
{_MARKER}
# Code Context System: refresh the index in the background after each commit.
( cc_refresh >/dev/null 2>&1 & ) || true
"""


def _ensure_gitignore(repo_root: Path) -> None:
    gi = repo_root / ".gitignore"
    line = ".code-context/"
    if gi.is_file():
        content = gi.read_text(encoding="utf-8", errors="ignore")
        if line not in content.splitlines():
            with open(gi, "a", encoding="utf-8") as fh:
                if content and not content.endswith("\n"):
                    fh.write("\n")
                fh.write(line + "\n")
    else:
        gi.write_text(line + "\n", encoding="utf-8")


def install_post_commit_hook(repo_root: Path) -> str:
    git_dir = repo_root / ".git"
    if not git_dir.exists():
        return f"no .git directory at {repo_root}; skipped hook install"
    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook = hooks_dir / "post-commit"

    _ensure_gitignore(repo_root)

    if not hook.exists():
        hook.write_text(_HOOK_BODY, encoding="utf-8")
        _make_executable(hook)
        return f"installed post-commit hook at {hook}"

    existing = hook.read_text(encoding="utf-8", errors="ignore")
    if _MARKER in existing:
        hook.write_text(_HOOK_BODY, encoding="utf-8")
        _make_executable(hook)
        return f"updated cc-managed post-commit hook at {hook}"

    # foreign hook: append our line (idempotent)
    append_line = "( cc_refresh >/dev/null 2>&1 & ) || true"
    if append_line not in existing:
        with open(hook, "a", encoding="utf-8") as fh:
            if existing and not existing.endswith("\n"):
                fh.write("\n")
            fh.write(f"\n{_MARKER}\n{append_line}\n")
        _make_executable(hook)
        return f"appended cc_refresh to existing post-commit hook at {hook}"
    return f"post-commit hook already contains cc_refresh at {hook}"


def _make_executable(path: Path) -> None:
    try:
        st = os.stat(path)
        os.chmod(path, st.st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        # on Windows, Git executes hooks via its bundled shell regardless of mode
        pass
