"""Watchdog auto-sync daemon (spec §8). Debounced incremental sync on file changes."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from ..config import Config
from ..parsers.registry import lang_for_path
from . import sync

logger = logging.getLogger(__name__)


class _DebouncedHandler(FileSystemEventHandler):
    def __init__(self, cfg: Config, repo_root: Path, debounce: float) -> None:
        self.cfg = cfg
        self.repo_root = repo_root
        self.debounce = debounce
        self._timer: threading.Timer | None = None
        self._lock = threading.Lock()

    def _relevant(self, path: str) -> bool:
        if ".code-context" in path or ".git" in path:
            return False
        return lang_for_path(path) is not None

    def on_any_event(self, event) -> None:  # noqa: ANN001
        if event.is_directory:
            return
        if not self._relevant(event.src_path):
            return
        self._schedule()

    def _schedule(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self.debounce, self._run)
            self._timer.daemon = True
            self._timer.start()

    def _run(self) -> None:
        try:
            res = sync.incremental_sync(self.cfg, self.repo_root)
            logger.info("watch sync: new=%d changed=%d deleted=%d",
                        res.indexed, res.reindexed, res.deleted)
        except Exception as exc:  # noqa: BLE001
            logger.warning("watch sync failed: %s", exc)


def start_watch(cfg: Config, repo_root: Path) -> Observer:
    handler = _DebouncedHandler(cfg, repo_root, cfg.sync.debounce_seconds)
    observer = Observer()
    observer.schedule(handler, str(repo_root), recursive=True)
    observer.daemon = True
    observer.start()
    logger.info("watchdog started on %s", repo_root)
    return observer
