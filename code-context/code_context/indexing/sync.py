"""Sync engine: full + incremental indexing (spec §8, Addendum A.5/A.8).

- full_index: index every eligible file, then resolve all edges, then rebuild graph.
- incremental_sync: diff walker scan against DB, reindex changed/new, mark deleted,
  expand dirty set with reverse import-dependents (1 hop, A.8), re-resolve edges for
  the dirty set, rebuild graph if edges changed.

A single-writer file lock (A.5) guards all write paths.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from filelock import FileLock, Timeout

from ..config import Config
from ..db import connection as db
from .edge_extractor import SymbolIndex, extract_edges, extract_http_rows
from .embedder import Embedder
from .indexer import index_file
from .walker import WalkStats, walk_repo

logger = logging.getLogger(__name__)


@dataclass
class SyncResult:
    indexed: int = 0
    reindexed: int = 0
    deleted: int = 0
    unchanged: int = 0
    edges_changed: bool = False
    degraded: int = 0
    errors: int = 0
    error_files: list[str] = field(default_factory=list)  # paths that failed (capped)
    stats: WalkStats = field(default_factory=WalkStats)


def _index_one_file(conn, wf, cfg: Config, result: SyncResult) -> bool:
    """Index one file inside a SAVEPOINT. On ANY failure, roll back just this file,
    record the error, and return False. Never raises — the run always continues (A.6).
    """
    conn.execute("SAVEPOINT f")
    try:
        source = wf.abs_path.read_bytes()
        index_file(conn, wf, source, max_error_ratio=cfg.index.max_error_ratio)
        conn.execute("RELEASE f")
        return True
    except Exception as exc:  # noqa: BLE001 — catch-all: one file must not kill the run
        try:
            conn.execute("ROLLBACK TO f")
            conn.execute("RELEASE f")
        except Exception:  # noqa: BLE001
            pass
        result.errors += 1
        if len(result.error_files) < 50:
            result.error_files.append(wf.rel_path)
        logger.warning("skipping %s after error: %s", wf.rel_path, exc)
        return False


def _writer_lock(repo_root: Path, timeout: float) -> FileLock:
    lock_path = repo_root / ".code-context" / ".writer.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    return FileLock(str(lock_path), timeout=timeout)


def _make_embedder(cfg: Config) -> Embedder:
    e = cfg.embedder
    return Embedder(e.model, device=e.device, batch_size=e.batch_size, normalize=e.normalize)


def _stored_dim(db_path: Path) -> int | None:
    """Read the persisted embedder dim from an existing index without loading a model."""
    if not db_path.is_file():
        return None
    try:
        conn = db.connect(db_path, read_only=True, bootstrap=False)
    except Exception:  # noqa: BLE001
        return None
    try:
        return db.get_embedder_dim(conn)
    finally:
        conn.close()


def _guard_embedder_dim(conn, embedder: Embedder) -> None:
    """Addendum A.3: persist/verify embedder model + dim."""
    if not embedder.available:
        return
    dim = embedder.dim
    stored_dim = db.get_embedder_dim(conn)
    if stored_dim is None:
        db.set_meta(conn, "embedder_model", embedder.model_name)
        db.set_meta(conn, "embedder_dim", str(dim))
        db.recreate_vec_table(conn, dim)  # ensure vec table matches probed dim
    elif stored_dim != dim:
        raise RuntimeError(
            f"embedder dim {dim} != index dim {stored_dim}; "
            f"run 'cc_index --reembed' to rebuild vectors"
        )
    else:
        stored_model = db.get_meta(conn, "embedder_model")
        if stored_model and stored_model != embedder.model_name:
            logger.warning("embedder model changed (%s -> %s); scores may drift",
                           stored_model, embedder.model_name)


def full_index(cfg: Config, repo_root: Path, *, reembed: bool = False,
               progress=None, embed: bool = True) -> SyncResult:
    """Full index of a repo.

    progress: optional callable(phase: str, done: int, total: int) invoked during
    the run so callers (e.g. the MCP job manager) can report live status.
    embed: if False, skip the embedding pass (lexical-first). Symbols, graph, and
    FTS are built so the index is immediately queryable; embeddings can be filled in
    later via embed_pending / a background pass. Default True.
    """
    def _report(phase: str, done: int = 0, total: int = 0) -> None:
        if progress is not None:
            try:
                progress(phase, done, total)
            except Exception:  # noqa: BLE001 — progress must never break indexing
                pass

    embedder = _make_embedder(cfg)
    embed_dim = embedder.dim or db.DEFAULT_EMBED_DIM
    db_path = db.db_path_for_repo(repo_root)
    lock = _writer_lock(repo_root, cfg.sync.lock_timeout_seconds)
    result = SyncResult()

    try:
        with lock:
            conn = db.connect(db_path, embed_dim=embed_dim)
            try:
                db.set_meta(conn, "repo_root_abs", str(repo_root.resolve()))
                _record_git_state(conn, repo_root)
                if reembed and embedder.available and embedder.dim:
                    db.recreate_vec_table(conn, embedder.dim)
                    db.set_meta(conn, "embedder_dim", str(embedder.dim))
                    db.set_meta(conn, "embedder_model", embedder.model_name)
                _guard_embedder_dim(conn, embedder)

                _report("scanning")
                stats = WalkStats()
                seen_paths: set[str] = set()
                walked = list(walk_repo(
                    repo_root,
                    languages=cfg.languages,
                    extra_ignore=cfg.ignore,
                    max_file_bytes=cfg.index.max_file_bytes,
                    stats=stats,
                ))
                result.stats = stats
                total = len(walked)

                conn.execute("BEGIN")
                for i, wf in enumerate(walked):
                    seen_paths.add(wf.rel_path)
                    # A.6: isolate each file in a SAVEPOINT so any failure (parse,
                    # recursion, encoding, unexpected) rolls back ONLY that file and
                    # the run continues. One bad file must never abort the index.
                    ok = _index_one_file(conn, wf, cfg, result)
                    if ok:
                        result.indexed += 1
                    if (i + 1) % 5 == 0 or (i + 1) == total:
                        _report("parsing", i + 1, total)

                # mark missing files deleted
                for r in conn.execute("SELECT id, path FROM files WHERE is_deleted=0").fetchall():
                    if r["path"] not in seen_paths:
                        _delete_file(conn, r["id"])
                        result.deleted += 1
                conn.commit()

                # resolve all edges (parse-once two-pass; reports its own progress)
                _report("resolving edges", 0, result.indexed)
                _rebuild_all_edges(conn, progress=_report)
                result.edges_changed = True

                db.set_meta(conn, "repo_root_hash", _repo_hash(repo_root))
                db.touch_index_built_at(conn)
                conn.commit()

                _report("building graph", result.indexed, total)
                _rebuild_graph(conn, repo_root)

                # batched embedding pass (fast on CPU vs. per-file). Skippable for a
                # lexical-first index; embeddings can be filled in later.
                if embed:
                    from .indexer import embed_pending
                    embed_pending(conn, embedder,
                                  batch_size=min(256, max(128, cfg.embedder.batch_size)),
                                  progress=_report)
                # Fold the (now-large) WAL back into index.db and truncate it. This
                # reclaims disk (the -wal can be GBs after a full index) and makes the
                # index self-contained so a later unclean exit can't make it look empty.
                db.checkpoint_wal(conn)
                _report("done", result.indexed, total)
            finally:
                conn.close()
    except Timeout:
        raise RuntimeError(
            f"another writer holds the lock (> {cfg.sync.lock_timeout_seconds}s); skipped"
        )
    return result


def incremental_sync(cfg: Config, repo_root: Path, *, progress=None) -> SyncResult:
    def _report(phase: str, done: int = 0, total: int = 0) -> None:
        if progress is not None:
            try:
                progress(phase, done, total)
            except Exception:  # noqa: BLE001
                pass

    embedder = _make_embedder(cfg)
    db_path = db.db_path_for_repo(repo_root)
    lock = _writer_lock(repo_root, cfg.sync.lock_timeout_seconds)
    result = SyncResult()

    try:
        with lock:
            # Use the dim already stored in the index (avoids loading the model just
            # to open the connection; the model loads lazily only if we embed).
            existing_dim = _stored_dim(db_path) or db.DEFAULT_EMBED_DIM
            conn = db.connect(db_path, embed_dim=existing_dim)
            try:
                db.set_meta(conn, "repo_root_abs", str(repo_root.resolve()))
                _record_git_state(conn, repo_root)

                # DB snapshot
                db_files = {
                    r["path"]: (r["content_hash"], r["id"])
                    for r in conn.execute(
                        "SELECT path, content_hash, id FROM files WHERE is_deleted=0")
                }

                # --- pass 1: cheap dirty detection (hashes only, no model load) ---
                _report("scanning")
                stats = WalkStats()
                current: dict[str, object] = {}
                to_index: list = []   # WalkedFile list of new/changed files
                for wf in walk_repo(
                    repo_root,
                    languages=cfg.languages,
                    extra_ignore=cfg.ignore,
                    max_file_bytes=cfg.index.max_file_bytes,
                    stats=stats,
                ):
                    current[wf.rel_path] = wf
                    prev = db_files.get(wf.rel_path)
                    if prev is None or prev[0] != wf.content_hash:
                        to_index.append((wf, prev is None))
                result.stats = stats

                deleted_paths = [p for p in db_files if p not in current]

                # Nothing changed -> return early WITHOUT ever loading the model.
                if not to_index and not deleted_paths:
                    result.unchanged = len(db_files)
                    return result

                # --- pass 2: we have work; now the embedder may load. Guard dims. ---
                _guard_embedder_dim(conn, embedder)

                dirty_paths: set[str] = set()
                n_changed = len(to_index)
                conn.execute("BEGIN")
                for i, (wf, is_new) in enumerate(to_index):
                    ok = _index_one_file(conn, wf, cfg, result)
                    if not ok:
                        continue
                    if is_new:
                        result.indexed += 1
                    else:
                        result.reindexed += 1
                    dirty_paths.add(wf.rel_path)
                    if (i + 1) % 5 == 0 or (i + 1) == n_changed:
                        _report("parsing", i + 1, n_changed)
                result.unchanged = len(db_files) - result.reindexed

                for path in deleted_paths:
                    _delete_file(conn, db_files[path][1])
                    result.deleted += 1
                    dirty_paths.add(path)
                conn.commit()

                if dirty_paths:
                    # A.8: expand dirty set with reverse import-dependents (1 hop)
                    _report("resolving edges", n_changed, n_changed)
                    expanded = _expand_reverse_dependents(conn, dirty_paths)
                    _rebuild_edges_for_paths(conn, expanded)
                    conn.commit()
                    result.edges_changed = True
                    db.touch_index_built_at(conn)
                    conn.commit()
                    _report("building graph", n_changed, n_changed)
                    _rebuild_graph(conn, repo_root)
                    # batched embedding pass for the newly/changed chunks
                    from .indexer import embed_pending
                    embed_pending(conn, embedder,
                                  batch_size=min(256, max(128, cfg.embedder.batch_size)),
                                  progress=_report)
                # keep the WAL tidy after a refresh too (folds changes into index.db)
                db.checkpoint_wal(conn)
                _report("done", n_changed, n_changed)
            finally:
                conn.close()
    except Timeout:
        raise RuntimeError(
            f"another writer holds the lock (> {cfg.sync.lock_timeout_seconds}s); skipped"
        )
    return result


def _delete_file(conn, file_id: int) -> None:
    chunk_ids = [r[0] for r in conn.execute(
        "SELECT id FROM chunks WHERE file_id=?", (file_id,))]
    if chunk_ids and db.has_vec(conn):
        conn.executemany("DELETE FROM chunk_vec WHERE rowid=?", [(c,) for c in chunk_ids])
    conn.execute("DELETE FROM chunks WHERE file_id=?", (file_id,))
    conn.execute("DELETE FROM edges WHERE src_file_id=? OR dst_file_id=?", (file_id, file_id))
    conn.execute("DELETE FROM symbols WHERE file_id=?", (file_id,))
    conn.execute("UPDATE files SET is_deleted=1 WHERE id=?", (file_id,))


def _expand_reverse_dependents(conn, dirty_paths: set[str]) -> set[str]:
    """Add files that import any dirty file (1 hop, A.8)."""
    expanded = set(dirty_paths)
    path_to_id = {r["path"]: r["id"] for r in conn.execute(
        "SELECT path, id FROM files")}
    id_to_path = {v: k for k, v in path_to_id.items()}
    dirty_ids = {path_to_id[p] for p in dirty_paths if p in path_to_id}
    if not dirty_ids:
        return expanded
    q = ",".join("?" * len(dirty_ids))
    for r in conn.execute(
        f"SELECT DISTINCT src_file_id FROM edges WHERE kind='imports' AND dst_file_id IN ({q})",
        tuple(dirty_ids),
    ):
        p = id_to_path.get(r["src_file_id"])
        if p:
            expanded.add(p)
    return expanded


def _rebuild_all_edges(conn, progress=None) -> None:
    """Full edge rebuild (F2 two-pass), parse-once.

    Each file is parsed a SINGLE time (tree-sitter is the cost) and its ParsedFile is
    reused for both passes, instead of re-reading + re-parsing every file twice:
      pass 1 writes imports + implements/extends edges (so the subtype map exists),
      then the SymbolIndex is rebuilt, then
      pass 2 writes calls (+ DI fanout) + HTTP endpoints.
    `progress(phase, done, total)` is reported per batch so the step is never silent.
    """
    from ..parsers.registry import parser_for_path

    conn.execute("BEGIN")
    conn.execute("DELETE FROM edges")
    try:
        conn.execute("DELETE FROM http_endpoints")  # F1: rebuilt per-file below
    except Exception:  # noqa: BLE001 — tolerate pre-005 DBs
        pass

    files = conn.execute(
        "SELECT id, path, lang FROM files WHERE is_deleted=0").fetchall()
    total = len(files)

    def _report(phase: str, done: int) -> None:
        if progress is not None and (done % 25 == 0 or done == total):
            try:
                progress(phase, done, total)
            except Exception:  # noqa: BLE001 — progress must never break indexing
                pass

    # Parse every file ONCE; keep the ParsedFile for both passes. Files that don't
    # parse (no parser / missing / unreadable) are simply skipped.
    parsed_files: list[tuple[int, str, object]] = []
    for i, r in enumerate(files, start=1):
        rel_path = r["path"]
        parser = parser_for_path(rel_path)
        if parser is not None:
            abs_path = _abs_path_for(conn, rel_path)
            if abs_path is not None and abs_path.is_file():
                try:
                    parsed = parser.parse_file(rel_path, abs_path.read_bytes())
                    parsed_files.append((r["id"], rel_path, parsed))
                except Exception:  # noqa: BLE001 — one bad file must not abort the rebuild
                    pass
        _report("resolving edges", i)

    # pass 1: imports + inheritance edges (from cached parses)
    index = SymbolIndex(conn)
    for i, (fid, rel_path, parsed) in enumerate(parsed_files, start=1):
        _write_file_edges(conn, index, fid, rel_path, parsed, phase="inherit")
        _report("resolving edges", i)

    # pass 2: rebuild index (now sees implements/extends) then calls + DI fanout + HTTP
    index2 = SymbolIndex(conn)
    for i, (fid, rel_path, parsed) in enumerate(parsed_files, start=1):
        _write_file_edges(conn, index2, fid, rel_path, parsed, phase="calls")
        _report("linking calls", i)
    conn.commit()


def _write_file_edges(conn, index: SymbolIndex, file_id: int, rel_path: str,
                      parsed, phase: str) -> None:
    """Write a single file's edges from an ALREADY-parsed ParsedFile (no re-parse)."""
    edges = extract_edges(conn=conn, index=index, file_id=file_id,
                          rel_path=rel_path, parsed=parsed, phase=phase)
    for e in edges:
        conn.execute(
            "INSERT INTO edges(src_symbol_id, src_file_id, dst_symbol_id, dst_file_id, kind) "
            "VALUES(?,?,?,?,?)",
            (e.src_symbol_id, e.src_file_id, e.dst_symbol_id, e.dst_file_id, e.kind),
        )
    if phase in ("all", "calls"):
        _resolve_file_http(conn, index, file_id, parsed)


def _rebuild_edges_for_paths(conn, paths: set[str]) -> None:
    if not paths:
        return
    index = SymbolIndex(conn)
    path_to_id = {r["path"]: r["id"] for r in conn.execute(
        "SELECT path, id FROM files WHERE is_deleted=0")}
    for p in paths:
        fid = path_to_id.get(p)
        if fid is None:
            continue
        conn.execute("DELETE FROM edges WHERE src_file_id=?", (fid,))
        _resolve_file_edges(conn, index, fid, p)


def _resolve_file_edges(conn, index: SymbolIndex, file_id: int, rel_path: str,
                        phase: str = "all") -> None:
    from ..parsers.registry import parser_for_path
    parser = parser_for_path(rel_path)
    if parser is None:
        return
    # Re-parse from disk (abs path = stored repo_root_abs + rel_path) so edge
    # resolution sees current source without caching every file's bytes in memory.
    abs_path = _abs_path_for(conn, rel_path)
    if abs_path is None or not abs_path.is_file():
        return
    parsed = parser.parse_file(rel_path, abs_path.read_bytes())
    edges = extract_edges(conn=conn, index=index, file_id=file_id,
                          rel_path=rel_path, parsed=parsed, phase=phase)
    for e in edges:
        conn.execute(
            "INSERT INTO edges(src_symbol_id, src_file_id, dst_symbol_id, dst_file_id, kind) "
            "VALUES(?,?,?,?,?)",
            (e.src_symbol_id, e.src_file_id, e.dst_symbol_id, e.dst_file_id, e.kind),
        )
    # F1: harvest HTTP routes/calls (only in the calls/all phase to avoid double-write)
    if phase in ("all", "calls"):
        _resolve_file_http(conn, index, file_id, parsed)


def _resolve_file_http(conn, index: SymbolIndex, file_id: int, parsed) -> None:
    """Write http_endpoints rows for a file (idempotent: clears the file's rows first).

    Guarded so an older DB without the http_endpoints table (pre-migration-005) never
    breaks indexing — the table is created by migration on write connections, but we
    tolerate its absence defensively.
    """
    try:
        conn.execute("DELETE FROM http_endpoints WHERE file_id=?", (file_id,))
        rows = extract_http_rows(index=index, file_id=file_id, parsed=parsed)
        for h in rows:
            conn.execute(
                "INSERT INTO http_endpoints(file_id, symbol_id, role, verb, raw_path, "
                "norm_path, line) VALUES(?,?,?,?,?,?,?)",
                (h.file_id, h.symbol_id, h.role, h.verb, h.raw_path, h.norm_path, h.line),
            )
    except Exception as exc:  # noqa: BLE001 — never let HTTP harvest break indexing
        logger.debug("http harvest skipped for file_id=%s: %s", file_id, exc)


def _abs_path_for(conn, rel_path: str) -> Path | None:
    root = db.get_meta(conn, "repo_root_abs")
    if root:
        return Path(root) / rel_path
    return None


def _repo_hash(repo_root: Path) -> str:
    import hashlib
    return hashlib.sha1(str(repo_root.resolve()).encode("utf-8")).hexdigest()


def _record_git_state(conn, repo_root: Path) -> None:
    """Store the branch + commit (+ submodules) the index was built from (no network)."""
    import json as _json

    from .gitinfo import get_git_info
    gi = get_git_info(repo_root)
    db.set_meta(conn, "indexed_is_git", "1" if gi.is_git else "0")
    db.set_meta(conn, "indexed_branch", gi.branch or "")
    db.set_meta(conn, "indexed_commit", gi.commit or "")
    db.set_meta(conn, "indexed_detached", "1" if gi.detached else "0")
    subs = {s.path: {"branch": s.branch, "commit": s.commit} for s in gi.submodules}
    db.set_meta(conn, "indexed_submodules", _json.dumps(subs))


def _rebuild_graph(conn, repo_root: Path) -> None:
    from ..graph.builder import build_and_cache
    build_and_cache(conn, repo_root)
