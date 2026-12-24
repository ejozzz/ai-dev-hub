"""Orchestrate: snapshot DB -> Markdown -> index as a code-context repo.

Keeps the DB-derived docs in their own repo (default ``~/.code-context/app-db``) so
they index/refresh independently of the source-code repos (same isolation principle
as docs_ingest -> app-docs). The caller (MCP tool) does the actual indexing via the
JobManager; this module just produces the folder and returns where it is.
"""

from __future__ import annotations

import os
from pathlib import Path

from .credentials import DbCredentials, load_credentials
from .snapshot import ALLOWLIST, SnapshotResult, snapshot_to_markdown


def default_out_dir() -> Path:
    override = os.environ.get("CODE_CONTEXT_DB_OUT")
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / ".code-context" / "app-db"


def run_snapshot(out_dir: str | None = None, creds: DbCredentials | None = None,
                 tables: list[str] | None = None,
                 lookup_row_cap: int = 0) -> SnapshotResult:
    """Snapshot to markdown using the saved credentials unless overridden."""
    creds = creds or load_credentials()
    if creds is None:
        raise ValueError(
            "no DB credentials saved. Call set_db_credentials first "
            "(or pass creds explicitly).")
    out = str(out_dir or default_out_dir())
    return snapshot_to_markdown(out, creds, tables=tables, lookup_row_cap=lookup_row_cap)


def allowlist_info() -> list[dict]:
    return [{"table": t, "entity": m["entity"], "label": m["label"], "note": m["note"]}
            for t, m in ALLOWLIST.items()]
