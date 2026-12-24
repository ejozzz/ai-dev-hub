"""Multi-repo registry: manage per-repo sessions and route tool calls (A.7).

The server may serve several repos (config.repo_roots or --repo flags). Each repo
has its own DB. Tools take an optional `repo` argument to pick one; if omitted and
only one repo is registered, that one is used. A shared embedder is reused across
all repos (loading the model once).
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from pathlib import Path

from ..config import Config, load_config
from ..db import connection as db
from ..indexing.embedder import Embedder
from .session import detect_repo_root

logger = logging.getLogger(__name__)

# Persisted set of repo roots that have been indexed, so a server restart can
# auto-re-attach them (their indexes live on disk) without the user re-adding.
# The path is overridable via CODE_CONTEXT_REGISTRY (used by tests to isolate it
# so test runs never pollute a developer's real registry).
def _registry_file() -> Path:
    override = os.environ.get("CODE_CONTEXT_REGISTRY")
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / ".code-context" / "registry.json"


def _load_persisted_roots() -> list[Path]:
    try:
        f = _registry_file()
        if f.is_file():
            data = json.loads(f.read_text(encoding="utf-8"))
            return [Path(p) for p in data.get("repos", [])]
    except (OSError, ValueError, json.JSONDecodeError):
        pass
    return []


def _save_persisted_roots(roots: list[Path]) -> None:
    try:
        f = _registry_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(
            json.dumps({"repos": [str(r) for r in roots]}, indent=2), encoding="utf-8")
    except OSError as exc:  # noqa: BLE001
        logger.debug("could not persist registry: %s", exc)


class RepoNotFoundError(Exception):
    pass


class IndexMissingError(Exception):
    """Raised when a repo has no index DB or an empty one."""


class RepoHandle:
    """A single repo's read-only connection + metadata. Lazily opened."""

    def __init__(self, name: str, root: Path) -> None:
        self.name = name
        self.root = root.resolve()
        # SQLite connections are not safe to share across threads, and the MCP
        # server dispatches tool calls on a worker-thread pool. Keep one read-only
        # connection per thread.
        self._local = threading.local()
        self._all_conns: list[sqlite3.Connection] = []
        self._lock = threading.Lock()

    @property
    def db_path(self) -> Path:
        return db.db_path_for_repo(self.root)

    @property
    def has_index(self) -> bool:
        return self.db_path.is_file()

    @property
    def conn(self) -> sqlite3.Connection:
        if not self.has_index:
            raise IndexMissingError(
                f"no index for repo '{self.name}' at {self.root}. "
                f"Run: cc_index --repo \"{self.root}\""
            )
        c = getattr(self._local, "conn", None)
        if c is None:
            c = db.connect(self.db_path, read_only=True, bootstrap=False)
            self._local.conn = c
            with self._lock:
                self._all_conns.append(c)
        return c

    def is_empty(self) -> bool:
        try:
            n = self.conn.execute(
                "SELECT COUNT(*) FROM files WHERE is_deleted=0").fetchone()[0]
            return n == 0
        except (sqlite3.OperationalError, IndexMissingError):
            return True

    def file_count(self) -> int:
        if not self.has_index:
            return 0
        try:
            return self.conn.execute(
                "SELECT COUNT(*) FROM files WHERE is_deleted=0").fetchone()[0]
        except sqlite3.OperationalError:
            return 0

    def status(self) -> dict:
        """Rich status for the dev-hub: index state, git branch/commit indexed vs
        current, a stale flag, and embedding progress. All local, no network."""
        from ..indexing.gitinfo import get_git_info

        out: dict = {"repo": self.name, "root": str(self.root),
                     "indexed": self.has_index}
        if not self.has_index:
            out["stale"] = None
            out["hint"] = "Not indexed. Run index_repo."
            return out

        conn = self.conn
        out["files"] = self.file_count()

        # embedding progress
        try:
            total = conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE should_embed=1").fetchone()[0]
            done = conn.execute(
                "SELECT COUNT(*) FROM chunks WHERE should_embed=1 AND is_embedded=1"
            ).fetchone()[0]
            out["embeddings"] = {"done": done, "total": total,
                                 "percent": (int(round(100 * done / total)) if total else 100)}
        except sqlite3.OperationalError:
            pass

        # git: what was indexed vs what's checked out now (incl. submodules)
        import json as _json

        from ..db import connection as dbmod
        indexed_is_git = dbmod.get_meta(conn, "indexed_is_git")
        indexed_branch = dbmod.get_meta(conn, "indexed_branch") or None
        indexed_commit = dbmod.get_meta(conn, "indexed_commit") or None
        try:
            indexed_subs = _json.loads(dbmod.get_meta(conn, "indexed_submodules") or "{}")
        except (ValueError, TypeError):
            indexed_subs = {}

        cur = get_git_info(self.root)
        cur_subs = {s.path: {"branch": s.branch, "commit": s.commit}
                    for s in cur.submodules}

        # per-submodule comparison
        sub_report = []
        stale_subs = []
        for path in sorted(set(indexed_subs) | set(cur_subs)):
            iv = indexed_subs.get(path, {})
            cv = cur_subs.get(path, {})
            changed = (iv.get("branch") != cv.get("branch")
                       or iv.get("commit") != cv.get("commit"))
            sub_report.append({
                "path": path,
                "indexed_branch": iv.get("branch"),
                "indexed_commit": (iv.get("commit") or "")[:12] or None,
                "current_branch": cv.get("branch"),
                "current_commit": (cv.get("commit") or "")[:12] or None,
                "stale": changed,
            })
            if changed:
                stale_subs.append(path)

        out["git"] = {
            "is_git": cur.is_git,
            "indexed_branch": indexed_branch,
            "indexed_commit": (indexed_commit[:12] if indexed_commit else None),
            "current_branch": cur.branch,
            "current_commit": cur.short_commit(),
            "detached": cur.detached,
            "submodules": sub_report,
        }

        if indexed_is_git is None:
            out["stale"] = None
            out["hint"] = ("Index predates branch tracking. Run refresh_repo to record "
                           "the current branch/commit.")
            return out
        if not cur.is_git:
            out["stale"] = False
            out["hint"] = "Not a git repo; nothing to compare."
            return out

        root_branch_changed = (indexed_branch or "") != (cur.branch or "")
        root_commit_changed = (indexed_commit or "") != (cur.commit or "")
        stale = root_branch_changed or root_commit_changed or bool(stale_subs)
        out["stale"] = stale
        out["stale_submodules"] = stale_subs

        if not stale:
            out["hint"] = "Index matches the checked-out branch/commit (root + submodules)."
        elif stale_subs and not (root_branch_changed or root_commit_changed):
            # the common case for your setup: a submodule moved, root didn't
            details = ", ".join(
                f"{s['path']} ({s['indexed_branch']}->{s['current_branch']})"
                if s["indexed_branch"] != s["current_branch"]
                else f"{s['path']} (new commit)"
                for s in sub_report if s["stale"]
            )
            out["hint"] = (f"Submodule(s) changed since indexing: {details}. "
                           "Run refresh_repo to sync the index.")
        elif root_branch_changed:
            out["hint"] = (f"Index is for branch '{indexed_branch}' but '{cur.branch}' "
                           "is checked out. Run refresh_repo to sync the index.")
        else:
            out["hint"] = ("Working tree moved to a new commit since indexing. "
                           "Run refresh_repo to pick up the changes.")
        return out

    def close(self) -> None:
        with self._lock:
            for c in self._all_conns:
                try:
                    c.close()
                except sqlite3.Error:
                    pass
            self._all_conns.clear()
        self._local = threading.local()


class RepoRegistry:
    """Holds config, a shared embedder, and one RepoHandle per repo."""

    def __init__(self, cfg: Config, repos: dict[str, Path]) -> None:
        self.cfg = cfg
        self._repos = {name: RepoHandle(name, root) for name, root in repos.items()}
        self._embedder: Embedder | None = None

    @classmethod
    def create(
        cls,
        repos: list[str | Path] | None = None,
        config_path: str | Path | None = None,
    ) -> "RepoRegistry":
        cfg = load_config(config_path)
        roots: list[Path] = []
        seen: set[Path] = set()

        def _add(p: Path) -> None:
            p = p.resolve()
            if p not in seen:
                seen.add(p)
                roots.append(p)

        if repos:
            # Explicit repo list = the complete set to serve. Do NOT fold in
            # persisted/configured roots (the caller is being specific).
            for r in repos:
                _add(Path(r))
            mapping = _name_repos(roots)
            inst = cls(cfg, mapping)
            inst._persist()
            return inst

        # No explicit repos: this is the "server startup" path. Auto-re-attach
        # previously-indexed repos (persisted) + configured roots that still have an
        # index on disk, so a restart transparently brings everything back.
        for r in _load_persisted_roots():
            if db.db_path_for_repo(r).is_file():
                _add(r)
        for r in cfg.resolved_repo_roots():
            if db.db_path_for_repo(r).is_file():
                _add(r)
        if not roots:
            _add(detect_repo_root())

        mapping = _name_repos(roots)
        inst = cls(cfg, mapping)
        inst._persist()  # normalize the persisted set to only what still exists
        return inst

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            e = self.cfg.embedder
            self._embedder = Embedder(e.model, device=e.device,
                                      batch_size=e.batch_size, normalize=e.normalize)
        return self._embedder

    def names(self) -> list[str]:
        return list(self._repos.keys())

    def _persist(self) -> None:
        """Save the set of indexed repo roots so restarts can auto-re-attach them."""
        roots = [h.root for h in self._repos.values() if h.has_index]
        _save_persisted_roots(roots)

    def add_repo(self, root: Path, name: str | None = None) -> str:
        """Register (or refresh) a repo at runtime so queries see it immediately.

        Returns the assigned repo name. If the root is already registered, its
        handle's connections are reset so a freshly-rebuilt index is picked up.
        """
        root = Path(root).resolve()
        # already registered? reset its connections to pick up new data.
        for n, h in self._repos.items():
            if h.root == root:
                h.close()
                self._persist()
                return n
        # assign a unique name (basename, disambiguated)
        chosen = name or root.name or str(root)
        final = chosen
        i = 2
        while final in self._repos:
            final = f"{chosen}#{i}"
            i += 1
        self._repos[final] = RepoHandle(final, root)
        self._persist()
        return final

    def remove_repo(self, repo: str, *, delete_index: bool = True) -> dict:
        """Remove a repo from the live server and (by default) delete its on-disk index.

        Deleting the index reclaims storage — that is the default. Pass
        delete_index=False to only unregister and keep the index on disk. Only ever
        deletes the repo's own `.code-context` directory (never the source tree),
        guarded against deleting anything outside that folder.
        """
        handle = self.resolve(repo)  # raises RepoNotFoundError if unknown
        name = handle.name
        root = handle.root
        handle.close()
        # drop from the live map
        self._repos = {n: h for n, h in self._repos.items() if h is not handle}
        self._persist()

        result = {"removed": name, "root": str(root), "index_deleted": False}
        if delete_index:
            cc_dir = (root / ".code-context").resolve()
            # safety: must be exactly <root>/.code-context and must exist
            if cc_dir.parent == root and cc_dir.name == ".code-context" and cc_dir.is_dir():
                import shutil
                freed = _dir_size_bytes(cc_dir)
                shutil.rmtree(cc_dir, ignore_errors=True)
                result["index_deleted"] = not cc_dir.exists()
                result["deleted_path"] = str(cc_dir)
                result["freed_bytes"] = freed
            else:
                result["note"] = "no .code-context directory to delete"
        return result

    def indexed_handles(self) -> list["RepoHandle"]:
        """All repo handles that have a populated index (skip missing/empty)."""
        out = []
        for h in self._repos.values():
            if h.has_index and not h.is_empty():
                out.append(h)
        return out

    def search_all(self, query: str, top_k: int | None = None) -> dict:
        """Cross-repo hybrid search: fan out to every indexed repo, merge + rerank.

        Each repo runs the normal hybrid search (vector + BM25 -> RRF -> per-repo
        rerank). Results are tagged with their repo and merged into a single ranked
        list by score, returning the global top_k. Per-repo scores are comparable
        because rerank normalizes RRF to [0, 1] within each repo.
        """
        from ..retrieval.search import search_code

        k = top_k or self.cfg.retrieval.top_k
        handles = self.indexed_handles()
        merged: list[dict] = []
        searched: list[str] = []
        errors: list[dict] = []

        for h in handles:
            try:
                # fetch up to k from each repo so the merge has enough candidates
                rows = search_code(h.conn, self.embedder, query, cfg=self.cfg, top_k=k)
            except Exception as exc:  # noqa: BLE001 — one bad repo shouldn't kill the query
                errors.append({"repo": h.name, "error": str(exc)})
                continue
            searched.append(h.name)
            for r in rows:
                r = dict(r)
                r["repo"] = h.name
                merged.append(r)

        merged.sort(key=lambda d: d.get("score", 0.0), reverse=True)
        payload = {
            "query": query,
            "repos_searched": searched,
            "results": merged[:k],
            "count": min(len(merged), k),
        }
        if errors:
            payload["errors"] = errors
        return payload

    def trace_http_bridge(self, endpoint: str | None = None,
                          repo: str | None = None) -> dict:
        """Cross-stack HTTP bridge (F1): link FE HTTP calls to BE routes across repos.

        Reads the http_endpoints table from every indexed repo (or just one, if `repo`
        is given) and correlates client calls to server routes by normalized verb+path.
        No cross-repo edges are persisted — the bridge is built in-memory at query time.
        """
        from ..graph.http_bridge import build_bridge, load_http_records

        if repo:
            handles = [self.resolve(repo)]
        else:
            handles = self.indexed_handles()

        records = []
        searched: list[str] = []
        errors: list[dict] = []
        for h in handles:
            try:
                recs = load_http_records(h.conn, h.name)
            except Exception as exc:  # noqa: BLE001 — one bad repo shouldn't kill the query
                errors.append({"repo": h.name, "error": str(exc)})
                continue
            searched.append(h.name)
            records.extend(recs)

        result = build_bridge(records, endpoint=endpoint)
        result["repos_searched"] = searched
        if endpoint:
            result["endpoint"] = endpoint
        if errors:
            result["errors"] = errors
        return result

    def trace_full_flow(self, endpoint: str, max_depth: int = 6) -> dict:
        """Full cross-stack flow trace for an endpoint (F4): UI -> FE -> HTTP -> BE -> DB.

        Composes the HTTP bridge (cross-repo) with within-repo graph traversal on both
        sides, emitting a Mermaid sequence diagram + collected DTOs. Reads all indexed
        repos so a frontend + backend pair traces as one flow.
        """
        from ..graph.flow_tracer import RepoCtx, trace_full_flow

        ctxs: list[RepoCtx] = []
        errors: list[dict] = []
        for h in self.indexed_handles():
            try:
                ctxs.append(RepoCtx(name=h.name, root=h.root, conn=h.conn))
            except Exception as exc:  # noqa: BLE001
                errors.append({"repo": h.name, "error": str(exc)})
        result = trace_full_flow(endpoint, ctxs, max_depth=max_depth)
        if errors:
            result["errors"] = errors
        return result

    def entity_graph(self, entity: str, repo: str | None = None, max_hops: int = 2) -> dict:
        """Trace a cross-domain knowledge graph correlating docs, code, and database."""
        from ..graph.entity_graph import build_entity_graph
        from ..graph.flow_tracer import RepoCtx

        handles = [self.resolve(repo)] if repo else list(self.indexed_handles())
        ctxs: list[RepoCtx] = []
        errors: list[dict] = []
        for h in handles:
            try:
                ctxs.append(RepoCtx(name=h.name, root=h.root, conn=h.conn))
            except Exception as exc:  # noqa: BLE001
                errors.append({"repo": h.name, "error": str(exc)})
        result = build_entity_graph(entity, ctxs, max_hops=max_hops)
        if errors:
            result["errors"] = errors
        return result

    def default_name(self) -> str | None:
        indexed = [n for n, h in self._repos.items() if h.has_index]
        if len(indexed) == 1:
            return indexed[0]
        if len(self._repos) == 1:
            return next(iter(self._repos))
        return None

    def resolve(self, repo: str | None) -> RepoHandle:
        """Pick a RepoHandle by name (or its path), or the sole/default repo."""
        if repo:
            if repo in self._repos:
                return self._repos[repo]
            # allow passing an absolute/relative path too
            target = Path(repo).resolve()
            for h in self._repos.values():
                if h.root == target:
                    return h
            raise RepoNotFoundError(
                f"unknown repo '{repo}'. Known: {', '.join(self.names()) or '(none)'}"
            )
        name = self.default_name()
        if name is None:
            raise RepoNotFoundError(
                f"multiple repos registered; pass repo=<name>. Known: {', '.join(self.names())}"
            )
        return self._repos[name]

    def info(self) -> list[dict]:
        out = []
        for h in self._repos.values():
            out.append({
                "name": h.name,
                "root": str(h.root),
                "indexed": h.has_index,
                "files": h.file_count(),
            })
        return out

    def close(self) -> None:
        # Best-effort WAL checkpoint on clean shutdown so any pending frames are folded
        # into index.db and the -wal is truncated (belt-and-suspenders on top of the
        # post-index checkpoint). Harmless if the connection can't checkpoint.
        for h in self._repos.values():
            try:
                if h.has_index:
                    db.checkpoint_wal(h.conn)
            except Exception:  # noqa: BLE001 — shutdown must never raise
                pass
        for h in self._repos.values():
            h.close()


def _dir_size_bytes(path: Path) -> int:
    """Total size of files under a directory (best-effort, for freed-space reporting)."""
    total = 0
    try:
        for p in path.rglob("*"):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return total


def _name_repos(roots: list[Path]) -> dict[str, Path]:
    """Assign short unique names to repos (basename, disambiguated by parent)."""
    names: dict[str, Path] = {}
    counts: dict[str, int] = {}
    for r in roots:
        base = r.name or str(r)
        counts[base] = counts.get(base, 0) + 1
    for r in roots:
        base = r.name or str(r)
        if counts[base] > 1:
            name = f"{r.parent.name}/{base}"
        else:
            name = base
        # ensure uniqueness
        final = name
        i = 2
        while final in names:
            final = f"{name}#{i}"
            i += 1
        names[final] = r
    return names
