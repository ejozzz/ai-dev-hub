"""Symbol-level diff between two git refs, layered on the file-level compare.

For each changed source file, parse its content at ref_a and ref_b and diff the
symbol sets: which functions/classes/methods were added, removed, or modified
(signature changed). Local only — reads blobs via `git show`, no network.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..parsers.registry import parser_for_path
from .gitcompare import CompareResult, FileChange, show_file_at_ref


@dataclass
class SymbolChange:
    qualified: str          # e.g. "ClassName.method" or "func"
    kind: str               # function|method|class|...
    change: str             # 'added' | 'removed' | 'modified'


@dataclass
class FileSymbolDiff:
    path: str
    status: str
    added: list[SymbolChange] = field(default_factory=list)
    removed: list[SymbolChange] = field(default_factory=list)
    modified: list[SymbolChange] = field(default_factory=list)

    def total(self) -> int:
        return len(self.added) + len(self.removed) + len(self.modified)


_MAX_DIFF_BYTES = 1_500_000  # skip symbol-diffing files larger than this


def _symbol_map(rel_path: str, source: bytes | None) -> dict[str, tuple[str, str]]:
    """path-scoped {qualified_name: (kind, signature)} for a file's content."""
    if source is None:
        return {}
    parser = parser_for_path(rel_path)
    if parser is None or len(source) > _MAX_DIFF_BYTES:
        return {}
    try:
        parsed = parser.parse_file(rel_path, source)
    except Exception:  # noqa: BLE001 — a bad blob must not break the whole compare
        return {}
    out: dict[str, tuple[str, str]] = {}
    for s in parsed.symbols:
        # qualified key = immediate parent + name (deduped so we never repeat the
        # parent segment, and disambiguated by line if the same key recurs).
        if s.parent and s.parent != s.name:
            qual = f"{s.parent}.{s.name}"
        else:
            qual = s.name
        key = qual
        if key in out:
            key = f"{qual}@{s.line_start}"
        out[key] = (s.kind, " ".join((s.signature or "").split()))
    return out


def diff_file_symbols(repo_root: Path, ref_a: str, ref_b: str,
                      fc: FileChange) -> FileSymbolDiff:
    out = FileSymbolDiff(path=fc.path, status=fc.status)
    if parser_for_path(fc.path) is None:
        return out  # not a parseable source file; file-level change already reported

    old_src = None if fc.status == "added" else show_file_at_ref(
        repo_root, ref_a, fc.old_path or fc.path)
    new_src = None if fc.status == "deleted" else show_file_at_ref(
        repo_root, ref_b, fc.path)

    old = _symbol_map(fc.old_path or fc.path, old_src)
    new = _symbol_map(fc.path, new_src)

    for q in new.keys() - old.keys():
        out.added.append(SymbolChange(q, new[q][0], "added"))
    for q in old.keys() - new.keys():
        out.removed.append(SymbolChange(q, old[q][0], "removed"))
    for q in old.keys() & new.keys():
        if old[q][1] != new[q][1]:   # signature changed
            out.modified.append(SymbolChange(q, new[q][0], "modified"))

    for lst in (out.added, out.removed, out.modified):
        lst.sort(key=lambda s: s.qualified)
    return out


def diff_symbols(repo_root: Path, cmp: CompareResult,
                 max_files: int = 300) -> list[FileSymbolDiff]:
    """Symbol-level diffs for the parseable files in a CompareResult."""
    out: list[FileSymbolDiff] = []
    processed = 0
    for fc in cmp.files:
        if parser_for_path(fc.path) is None:
            continue
        if processed >= max_files:
            break
        fsd = diff_file_symbols(repo_root, cmp.ref_a, cmp.ref_b, fc)
        if fsd.total() > 0:
            out.append(fsd)
        processed += 1
    return out
