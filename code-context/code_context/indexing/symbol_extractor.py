"""Turn a ParsedFile into DB-ready symbol rows (spec §5.3).

Builds qualified names by walking the parent chain and prefixing with the module
name derived from the file path (path minus root, '/' -> '.').
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath

from ..parsers.base import ParsedFile, RawSymbol


@dataclass
class ExtractedSymbol:
    name: str
    qualified_name: str
    kind: str
    line_start: int
    line_end: int
    col_start: int
    col_end: int
    signature: str
    docstring: str | None
    parent_key: str | None      # qualified name of parent (for parent_id linking)
    qualified_key: str          # this symbol's qualified name (unique within file scope)
    content_hash: str


def module_name_for(rel_path: str) -> str:
    """Derive a module-ish name from a repo-relative posix path.

    src/auth/session.py -> src.auth.session
    web/util.js         -> web.util
    auth/__init__.py    -> auth
    """
    p = PurePosixPath(rel_path)
    stem_parts = list(p.parts)
    # drop extension on the last part
    last = p.stem
    stem_parts[-1] = last
    if last == "__init__":
        stem_parts = stem_parts[:-1]
    elif last == "index":
        # index.ts re-export barrel: treat as the package dir
        stem_parts = stem_parts[:-1]
    return ".".join(stem_parts)


def _symbol_hash(rs: RawSymbol) -> str:
    key = f"{rs.kind}|{rs.name}|{rs.signature}|{rs.line_start}-{rs.line_end}|{rs.docstring or ''}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()


def extract_symbols(rel_path: str, parsed: ParsedFile) -> list[ExtractedSymbol]:
    module = module_name_for(rel_path)
    out: list[ExtractedSymbol] = []

    # RawSymbols carry `parent` as the enclosing symbol *name*. To build unique
    # qualified names we track the most recent qualified name per simple name using
    # the symbol ordering (parents are emitted before their children by the parser).
    name_to_qualified: dict[str, str] = {}

    for rs in parsed.symbols:
        if rs.parent and rs.parent in name_to_qualified:
            parent_qual = name_to_qualified[rs.parent]
            parent_key = parent_qual
        elif rs.parent:
            parent_qual = f"{module}.{rs.parent}" if module else rs.parent
            parent_key = parent_qual
        else:
            parent_qual = module
            parent_key = None

        qualified = f"{parent_qual}.{rs.name}" if parent_qual else rs.name
        name_to_qualified[rs.name] = qualified

        out.append(
            ExtractedSymbol(
                name=rs.name,
                qualified_name=qualified,
                kind=rs.kind,
                line_start=rs.line_start,
                line_end=rs.line_end,
                col_start=rs.col_start,
                col_end=rs.col_end,
                signature=rs.signature,
                docstring=rs.docstring,
                parent_key=parent_key,
                qualified_key=qualified,
                content_hash=_symbol_hash(rs),
            )
        )
    return out
