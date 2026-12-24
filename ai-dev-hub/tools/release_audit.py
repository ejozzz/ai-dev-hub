#!/usr/bin/env python3
"""Release Audit (read-only proof) — verify a list of tickets against a target branch.

For a lead who must CHECK others' work: given approved ticket numbers, a source
branch (where fixes live) and a target branch (e.g. prod), this reports per ticket:
  - the commits that belong to the ticket (found on source by ticket id)
  - for each, whether it is ALREADY PRESENT on target (patch-id equivalence, so it
    matches even after cherry-pick gave it a new SHA) or MISSING
  - which files each commit touches, flagging Liquibase master/include files and
    binary templates (.docx/.rtf) as danger zones.

READ-ONLY: only `git log`, `git show`, `git patch-id`, `git diff-tree`. No merge,
no cherry-pick, no push, no branch changes.

Usage:
  python release_audit.py --repo <path> --source <ref> --target <ref> \
      --tickets 33828 28370 33997 34051 33238 33243 34086
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass, field


def git(repo: str, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if out.returncode != 0:
        return ""
    return out.stdout


def commit_patch_id(repo: str, sha: str) -> str | None:
    """Stable hash of a commit's DIFF (survives cherry-pick / rebase / new SHA).

    Uses raw bytes end-to-end (git show | git patch-id) so binary/non-UTF8 diffs
    don't crash decoding — patch-id only needs the byte stream, not text.
    """
    show = subprocess.run(["git", "-C", repo, "show", sha], capture_output=True)
    if show.returncode != 0 or not show.stdout:
        return None
    pid = subprocess.run(["git", "-C", repo, "patch-id", "--stable"],
                         input=show.stdout, capture_output=True)
    line = pid.stdout.decode("utf-8", "replace").strip().split()
    return line[0] if line else None


def target_patch_ids(repo: str, target: str, base: str) -> dict[str, str]:
    """All patch-ids present on target since the merge-base with source.
    Returns {patch_id: sha} so we can say 'this change is already on target'."""
    rng = f"{base}..{target}" if base else target
    shas = git(repo, "rev-list", rng).split()
    ids: dict[str, str] = {}
    for sha in shas:
        pid = commit_patch_id(repo, sha)
        if pid:
            ids[pid] = sha
    return ids


@dataclass
class CommitInfo:
    sha: str
    subject: str
    date: str
    author: str
    files: list[str] = field(default_factory=list)
    patch_id: str | None = None
    present: bool = False
    present_as: str | None = None


LIQUIBASE_HINTS = ("master.xml", "app-changelog.xml", "/liquibase/", "changelog")
BINARY_HINTS = (".docx", ".rtf", ".xlsx", ".pdf", ".jar", ".zip", ".png", ".jpg")


def classify(files: list[str]) -> list[str]:
    flags = []
    if any(any(h in f.lower() for h in LIQUIBASE_HINTS) for f in files):
        flags.append("LIQUIBASE")
    if any(f.lower().endswith(BINARY_HINTS) for f in files):
        flags.append("BINARY")
    return flags


def ticket_commits(repo: str, source: str, base: str, ticket: str) -> list[CommitInfo]:
    """Real change commits on source (since base) referencing the ticket.

    - `--no-merges` drops merge bubbles; we want the commits that carry the diff.
    - Search both subject and body (some tickets are only named in the body).
    - De-duplicate by patch-id so the same change cherry-picked several times on
      source collapses to ONE logical change (what the lead actually promotes).
    """
    rng = f"{base}..{source}" if base else source
    fmt = "%H%x1f%s%x1f%ad%x1f%an"
    raw = git(repo, "log", rng, "--no-merges", f"--grep={ticket}", "--regexp-ignore-case",
              "--date=short", f"--pretty=format:{fmt}")
    commits: list[CommitInfo] = []
    seen_pid: set[str] = set()
    for line in raw.splitlines():
        if not line.strip():
            continue
        parts = line.split("\x1f")
        if len(parts) < 4:
            continue
        sha, subj, date, author = parts[0], parts[1], parts[2], parts[3]
        pid = commit_patch_id(repo, sha)
        if pid and pid in seen_pid:
            continue  # same change already listed for this ticket
        if pid:
            seen_pid.add(pid)
        files = git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", sha).split("\n")
        files = [f for f in files if f.strip()]
        commits.append(
            CommitInfo(sha=sha[:9], subject=subj, date=date, author=author,
                       files=files, patch_id=pid)
        )
    return commits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--tickets", nargs="+", required=True)
    args = ap.parse_args()

    repo, source, target = args.repo, args.source, args.target

    base = git(repo, "merge-base", source, target).strip()
    print(f"\n{'='*78}")
    print(f"RELEASE AUDIT   source={source}   target={target}")
    print(f"merge-base={base[:9] or '(none)'}")
    print(f"{'='*78}\n")

    print("Indexing changes already on target (by patch-id)...")
    tgt_ids = target_patch_ids(repo, target, base)
    print(f"  {len(tgt_ids)} commits on target since merge-base.\n")

    grand_missing = 0
    for ticket in args.tickets:
        commits = ticket_commits(repo, source, base, ticket)
        print(f"\n{'-'*78}")
        if not commits:
            print(f"TICKET {ticket}:  no commits found on {source} referencing this id")
            print(f"   -> verify the ticket number / that it was merged to source.")
            continue
        print(f"TICKET {ticket}:  {len(commits)} change commit(s) on source")
        for c in commits:
            if c.patch_id is None:
                c.patch_id = commit_patch_id(repo, c.sha)
            if c.patch_id and c.patch_id in tgt_ids:
                c.present = True
                c.present_as = tgt_ids[c.patch_id][:9]
            status = (f"PRESENT (as {c.present_as})" if c.present else "MISSING  <-- not on target")
            flags = classify(c.files)
            flag_s = ("  [" + ",".join(flags) + "]") if flags else ""
            print(f"   {c.sha}  {c.date}  {status}{flag_s}")
            print(f"      {c.subject[:88]}")
            print(f"      author: {c.author} | files: {len(c.files)}")
            if flags:
                for f in c.files:
                    if any(h in f.lower() for h in LIQUIBASE_HINTS) or f.lower().endswith(BINARY_HINTS):
                        print(f"         ! {f}")
            if not c.present:
                grand_missing += 1

    print(f"\n{'='*78}")
    print(f"SUMMARY: {grand_missing} commit(s) across the ticket list are MISSING from {target}.")
    print(f"{'='*78}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
