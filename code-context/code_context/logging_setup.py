"""Logging setup (Addendum A.9). File-based rotating logs under .code-context/logs/.

CRITICAL: the MCP server communicates over stdio, so server logs must NEVER go to
stdout/stderr — route them to file only.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logging(repo_root: Path, *, to_console: bool, level: int = logging.INFO) -> None:
    root = logging.getLogger("code_context")
    root.setLevel(level)
    root.handlers.clear()

    log_dir = repo_root / ".code-context" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(
        log_dir / "code-context.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    fh.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    ))
    root.addHandler(fh)

    if to_console:
        ch = logging.StreamHandler()
        ch.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        root.addHandler(ch)

    # never propagate to the root logger (which may print to stderr)
    root.propagate = False
