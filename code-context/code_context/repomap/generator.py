"""Token-budgeted repo map (spec §10). Port of aider's approach.

1. Rank files by the max pagerank of their symbols.
2. Greedily add highest-ranked files until the token budget is exhausted.
3. Node text: `path: sym1, sym2, ...` (top 5 symbols by pagerank in that file).

Output: a single indented tree string with path-prefix sharing.
"""

from __future__ import annotations

import sqlite3

from ..indexing.chunker import approx_tokens

_TOP_SYMBOLS_PER_FILE = 5


def _ranked_files(conn: sqlite3.Connection) -> list[tuple[str, list[str]]]:
    """Return files ordered by max symbol pagerank, each with its top symbols."""
    rows = conn.execute(
        """
        SELECT f.path AS path, s.name AS name, s.pagerank_score AS pr, s.kind AS kind
        FROM files f
        JOIN symbols s ON s.file_id = f.id
        WHERE f.is_deleted = 0 AND s.kind != 'file'
        """
    ).fetchall()

    by_file: dict[str, list[tuple[str, float]]] = {}
    file_max: dict[str, float] = {}
    for r in rows:
        by_file.setdefault(r["path"], []).append((r["name"], r["pr"] or 0.0))
        file_max[r["path"]] = max(file_max.get(r["path"], 0.0), r["pr"] or 0.0)

    ordered = sorted(file_max.keys(), key=lambda p: file_max[p], reverse=True)
    out: list[tuple[str, list[str]]] = []
    for path in ordered:
        syms = sorted(by_file[path], key=lambda t: t[1], reverse=True)
        names: list[str] = []
        seen: set[str] = set()
        for name, _pr in syms:
            if name in seen:
                continue
            seen.add(name)
            names.append(name)
            if len(names) >= _TOP_SYMBOLS_PER_FILE:
                break
        out.append((path, names))
    return out


def _render_tree(entries: list[tuple[str, list[str]]]) -> str:
    """Render selected (path, symbols) entries as an indented tree."""
    # Build a nested dict of directories -> children; leaves carry symbol lists.
    root: dict = {}
    for path, syms in entries:
        parts = path.split("/")
        node = root
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = syms  # leaf: list of symbol names

    lines: list[str] = []

    def walk(node: dict, depth: int) -> None:
        for key in sorted(node.keys()):
            val = node[key]
            indent = "  " * depth
            if isinstance(val, dict):
                lines.append(f"{indent}{key}/")
                walk(val, depth + 1)
            else:
                sym_str = ", ".join(val) if val else ""
                lines.append(f"{indent}{key}: {sym_str}" if sym_str else f"{indent}{key}")

    walk(root, 0)
    return "\n".join(lines)


def generate_repo_map(conn: sqlite3.Connection, budget_tokens: int = 600) -> str:
    ranked = _ranked_files(conn)
    selected: list[tuple[str, list[str]]] = []
    used = 0
    for path, syms in ranked:
        entry_text = f"{path}: {', '.join(syms)}"
        cost = approx_tokens(entry_text)
        if selected and used + cost > budget_tokens:
            break
        selected.append((path, syms))
        used += cost
    if not selected:
        return ""
    return _render_tree(selected)
