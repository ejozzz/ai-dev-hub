"""Orchestrate: convert document folder (.docx/.doc/.pdf/.md/.txt) -> clean docs repo -> index.

Keeps doc repos isolated (default ``~/.code-context/docs/<repo_name>``) so that document
updates never trigger code re-indexing (and vice versa). The caller (MCP tool) does the
actual indexing via the JobManager; this module stages the markdown and text files and
returns conversion stats and paths.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .convert import convert_folder


def default_out_dir(repo_name: str) -> Path:
    """Return default target directory for converted docs: ~/.code-context/docs/<repo_name>.

    Can be overridden via the CODE_CONTEXT_DOCS_OUT environment variable.
    """
    override = os.environ.get("CODE_CONTEXT_DOCS_OUT")
    if override:
        return Path(override) / repo_name
    return Path(os.path.expanduser("~")) / ".code-context" / "docs" / repo_name


def is_docs_only_dir(src_dir: str | Path) -> bool:
    """Return True if src_dir contains document files (.docx, .doc, .pdf)
    and does not contain source code files. Used by index_repo to auto-detect
    documentation folders and route to ingest_docs.
    """
    src = Path(src_dir).expanduser().resolve()
    if not src.is_dir():
        return False

    doc_exts = {".pdf", ".docx", ".doc"}
    code_exts = {
        ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
        ".mts", ".cts", ".java", ".cs", ".cshtml", ".razor", ".vue",
    }
    ignored_dirs = {
        ".git", "node_modules", "dist", "build", ".venv", "venv",
        ".code-context", "target", "bin", "obj", ".idea", ".vscode",
    }

    has_doc = False
    has_code = False
    count = 0

    for p in src.rglob("*"):
        if p.is_dir():
            if p.name in ignored_dirs:
                continue
            continue
        ext = p.suffix.lower()
        if ext in code_exts:
            has_code = True
            break
        if ext in doc_exts:
            has_doc = True
        count += 1
        if count > 5000:
            break

    return has_doc and not has_code


def run_docs_ingest(
    src_dir: str,
    out_dir: str | None = None,
    repo_name: str | None = None,
) -> dict[str, Any]:
    """Validate src_dir, derive repo_name and out_dir if omitted, convert docs to markdown,
    and return conversion summary and resolved paths.

    Raises:
        ValueError: if src_dir does not exist or is not a directory.
    """
    src = Path(src_dir).expanduser().resolve()
    if not src.is_dir():
        raise ValueError(f"source path is not a directory: {src_dir}")

    if not repo_name:
        name = src.name.strip() or "docs"
        if not name.lower().endswith("docs"):
            repo_name = f"{name}-docs"
        else:
            repo_name = name

    target = Path(out_dir).expanduser().resolve() if out_dir else default_out_dir(repo_name).resolve()

    stats = convert_folder(str(src), str(target))

    return {
        "repo_name": repo_name,
        "source_path": str(src),
        "target_dir": str(target),
        "stats": stats,
        "written": stats.get("written", []),
        "errors": stats.get("errors", []),
        "total_written": len(stats.get("written", [])),
    }

