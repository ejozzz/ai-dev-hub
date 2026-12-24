"""Indexing job manager for on-demand indexing via the MCP server.

Runs full/incremental indexing on background worker threads, tracks per-job status
and progress, and invokes a completion callback (used to register a freshly-indexed
repo in the live registry). Supports blocking runs too (run_sync).

Concurrency: each repo already has an OS-level single-writer lock (sync.py), so
concurrent jobs against *different* repos are safe; a second job against the same
repo will wait on the lock (or time out per config).
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..config import Config
from ..indexing import sync


def _fmt_duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    if seconds < 60:
        return f"{seconds}s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}m {s}s" if s else f"{m}m"
    h, m = divmod(m, 60)
    return f"{h}h {m}m" if m else f"{h}h"


@dataclass
class Job:
    id: str
    repo_path: str
    repo_name: str
    mode: str                      # 'full' | 'incremental'
    status: str = "queued"         # queued | running | done | error
    phase: str = ""
    done: int = 0
    total: int = 0
    queryable: bool = False        # True once lexical index is built (before embedding)
    started_at: float = 0.0
    finished_at: float = 0.0
    phase_started_at: float = 0.0  # start time of the current phase (for rate/ETA)
    result: dict | None = None
    error: str | None = None

    def set_phase(self, phase: str, done: int = 0, total: int = 0) -> None:
        if phase != self.phase:
            self.phase = phase
            self.phase_started_at = time.time()
        self.done = done
        self.total = total

    def _percent(self) -> int | None:
        if self.total > 0:
            return int(round(100 * self.done / self.total))
        return None

    def _eta_seconds(self) -> float | None:
        if self.status != "running" or self.total <= 0 or self.done <= 0:
            return None
        elapsed = time.time() - (self.phase_started_at or self.started_at)
        if elapsed <= 0:
            return None
        rate = self.done / elapsed  # units/sec in the current phase
        if rate <= 0:
            return None
        remaining = max(0, self.total - self.done)
        return remaining / rate

    def _summary(self) -> str:
        if self.status == "done":
            return f"{self.repo_name}: done"
        if self.status == "error":
            return f"{self.repo_name}: error — {self.error}"
        pct = self._percent()
        parts = [f"{self.repo_name}:", self.phase or self.status]
        if pct is not None:
            parts.append(f"{pct}% ({self.done}/{self.total})")
        eta = self._eta_seconds()
        if eta is not None:
            parts.append(f"~{_fmt_duration(eta)} left")
        if self.queryable and self.status == "running":
            parts.append("· queryable now")
        return " ".join(parts)

    def to_dict(self) -> dict:
        d = {
            "job_id": self.id,
            "repo": self.repo_name,
            "path": self.repo_path,
            "mode": self.mode,
            "status": self.status,
            "phase": self.phase,
            "done": self.done,
            "total": self.total,
            "queryable": self.queryable,
            "summary": self._summary(),
        }
        pct = self._percent()
        if pct is not None:
            d["percent"] = pct
        eta = self._eta_seconds()
        if eta is not None:
            d["eta_seconds"] = int(eta)
            d["eta"] = _fmt_duration(eta)
        if self.started_at:
            d["elapsed_s"] = round((self.finished_at or time.time()) - self.started_at, 2)
        if self.result is not None:
            d["result"] = self.result
        if self.error is not None:
            d["error"] = self.error
        return d


class JobManager:
    """Thread-backed manager for indexing jobs."""

    def __init__(self, cfg: Config, on_complete: Callable[[Path, str], None] | None = None,
                 *, embed: bool = True) -> None:
        self.cfg = cfg
        self._on_complete = on_complete
        self.embed = embed          # if False, lexical-only (skip the embedding phase)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    # ---- public API ----

    def submit(self, repo_path: Path, repo_name: str, mode: str = "full",
               *, reembed: bool = False) -> Job:
        """Start an indexing job on a background thread; returns immediately."""
        job = self._new_job(repo_path, repo_name, mode)
        t = threading.Thread(target=self._run, args=(job, reembed), daemon=True)
        t.start()
        return job

    def run_sync(self, repo_path: Path, repo_name: str, mode: str = "full",
                 *, reembed: bool = False) -> Job:
        """Run an indexing job on the calling thread (blocking); returns the Job."""
        job = self._new_job(repo_path, repo_name, mode)
        self._run(job, reembed)
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def all_jobs(self) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.started_at, reverse=True)

    # ---- internals ----

    def _new_job(self, repo_path: Path, repo_name: str, mode: str) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], repo_path=str(repo_path),
                  repo_name=repo_name, mode=mode)
        with self._lock:
            self._jobs[job.id] = job
        return job

    def _run(self, job: Job, reembed: bool) -> None:
        job.status = "running"
        job.started_at = time.time()
        repo = Path(job.repo_path)

        def progress(phase: str, done: int, total: int) -> None:
            job.set_phase(phase, done, total)

        try:
            if job.mode == "incremental":
                res = sync.incremental_sync(self.cfg, repo, progress=progress)
                self._finish_result(job, res)
                job.status = "done"
                job.set_phase("done")
                job.finished_at = time.time()
                self._register(repo, job.repo_name)
                return

            # Full index. Lexical-first: build symbols + graph + FTS (fast) so the
            # repo becomes queryable immediately, register it, THEN embed in the
            # same background job. `queryable=True` on the job marks that point.
            res = sync.full_index(self.cfg, repo, reembed=reembed,
                                  progress=progress, embed=False)
            self._finish_result(job, res)
            # repo is now queryable (lexical); register so tools see it right away
            job.queryable = True
            self._register(repo, job.repo_name)

            if self.embed:
                job.set_phase("embedding")
                self._embed(job, repo, progress)

            job.status = "done"
            job.phase = "done"
            job.finished_at = time.time()
        except Exception as exc:  # noqa: BLE001
            job.status = "error"
            job.error = str(exc)
            job.finished_at = time.time()

    def _embed(self, job: Job, repo: Path, progress) -> None:
        from ..db import connection as db
        from ..indexing.embedder import Embedder
        from ..indexing.indexer import embed_pending
        e = self.cfg.embedder
        embedder = Embedder(e.model, device=e.device, batch_size=e.batch_size,
                            normalize=e.normalize)
        conn = db.connect(db.db_path_for_repo(repo))
        try:
            embed_pending(conn, embedder,
                          batch_size=min(256, max(128, e.batch_size)), progress=progress)
        finally:
            conn.close()

    def _finish_result(self, job: Job, res) -> None:
        job.result = {
            "indexed": res.indexed,
            "reindexed": res.reindexed,
            "deleted": res.deleted,
            "unchanged": res.unchanged,
            "skipped_binary": res.stats.skipped_binary,
            "skipped_large": res.stats.skipped_large,
            "errors": res.errors,
            "error_files": res.error_files,
        }

    def _register(self, repo: Path, name: str) -> None:
        if self._on_complete is not None:
            try:
                self._on_complete(repo, name)
            except Exception:  # noqa: BLE001
                pass
