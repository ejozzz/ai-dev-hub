"""fastmcp entrypoint wiring all MCP tools (spec §11, Addendum A.5/A.7/A.9).

The server is read-only against the index DB(s) and may serve multiple repos. Each
tool accepts an optional `repo` argument; when omitted and only one repo is indexed,
that one is used. Path-based tools resolve partial paths. Missing/empty indexes
produce actionable errors instead of raw SQLite failures. Every response includes a
compact `usage_hint` footer suggesting the next best tool.
"""

from __future__ import annotations

import functools
import logging
from pathlib import Path

from fastmcp import FastMCP

from ..db import connection as db
from ..graph import queries as gq
from ..repomap.generator import generate_repo_map
from ..retrieval import router as rt
from ..retrieval.search import search_code
from . import discovery, file_tools, pathutil, symbols_tools
from .jobs import JobManager
from .registry import IndexMissingError, RepoNotFoundError, RepoRegistry

logger = logging.getLogger(__name__)


def _human_bytes(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"


def build_server(registry: RepoRegistry) -> FastMCP:
    mcp = FastMCP("code-context")
    cfg = registry.cfg

    # Job manager for on-demand indexing. On completion, register the repo in the
    # live registry so subsequent queries see it without a server restart.
    jobs = JobManager(cfg, on_complete=lambda root, name: registry.add_repo(root, name))

    def _pick(repo: str | None):
        """Resolve a repo handle, raising a tool-friendly error dict via exceptions."""
        return registry.resolve(repo)

    def _guard(fn):
        """Wrap a tool body to convert repo/index errors into structured payloads.

        functools.wraps preserves the original signature so fastmcp introspects the
        real parameters (not *args/**kwargs).
        """
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except IndexMissingError as exc:
                return {"error": str(exc),
                        "hint": "Index the repo first, then retry."}
            except RepoNotFoundError as exc:
                return {"error": str(exc), "repos": registry.info()}
        return wrapper

    def _resolve_file(handle, path: str):
        """Return (resolved_path, None) or (None, error_payload)."""
        res = pathutil.resolve_path(handle.conn, path)
        if res.ok:
            return res.exact, None
        return None, pathutil.resolution_error(path, res)

    @mcp.tool
    @_guard
    def list_repos() -> dict:
        """List the repositories this server can query, with index status."""
        return {"repos": registry.info(), "default": registry.default_name(),
                "usage_hint": "Pass repo=<name> to tools when more than one is indexed. "
                              "Use discover_repos + index_workspace to add repos on the fly."}

    @mcp.tool
    @_guard
    def repo_status(repo: str = None) -> dict:
        """Index + git status for a repo (or all repos): indexed vs current branch/
        commit, a `stale` flag, embedding progress, and file count.

        Designed for a dev-hub / IDE integration: `stale=true` means the checked-out
        branch or commit differs from what was indexed — call refresh_repo to re-sync.
        Omit `repo` to get status for every registered repo. All local, no network.
        """
        if repo:
            return registry.resolve(repo).status()
        statuses = [h.status() for h in registry._repos.values()]  # noqa: SLF001
        stale = [s["repo"] for s in statuses if s.get("stale")]
        return {"repos": statuses, "stale_repos": stale,
                "usage_hint": ("Repos with stale=true need refresh_repo to match the "
                               "checked-out branch." if stale else
                               "All indexed repos match their checked-out branch.")}

    # ---- on-demand indexing tools ----

    @mcp.tool
    @_guard
    def discover_repos(workspace_path: str) -> dict:
        """Find indexable repositories under a workspace directory (does not index).

        Detects git repos, or falls back to source-bearing folders. Use the returned
        paths with index_workspace or index_repo.
        """
        root = Path(workspace_path).expanduser()
        if not root.is_dir():
            return {"error": f"not a directory: {workspace_path}"}
        cands = discovery.discover_repos(root)
        return {
            "workspace": str(root.resolve()),
            "repos": [
                {"path": str(c.root), "kind": c.kind,
                 "indexable_files": c.indexable_files, "already_indexed": c.already_indexed}
                for c in cands
            ],
            "count": len(cands),
            "usage_hint": "Call index_workspace to index all of these, or index_repo for one.",
        }

    @mcp.tool
    @_guard
    def index_repo(path: str, background: bool = True, reembed: bool = False,
                   force: bool = False) -> dict:
        """Index a repository, or INSTANTLY re-attach one that's already indexed.

        - If the repo already has an index on disk and force=false: it is re-attached
          immediately (no rebuild) and made queryable at once. This is what you want
          after a server restart or to re-add a previously indexed repo.
        - If there is no index yet (or force=true): a full lexical-first index runs in
          the background (symbols/graph/text first, embeddings after). Poll
          index_status for progress. Set force=true to rebuild an existing index from
          scratch (rarely needed — prefer refresh_repo to pick up code changes).
        """
        repo = Path(path).expanduser().resolve()
        if not repo.is_dir():
            return {"error": f"not a directory: {path}"}
        name = repo.name or str(repo)

        already_indexed = db.db_path_for_repo(repo).is_file()
        if already_indexed and not force and not reembed:
            # Instant re-attach: register the existing index; no rebuild.
            reg_name = registry.add_repo(repo, name)
            handle = registry.resolve(reg_name)
            files = handle.file_count()
            return {"attached": True, "repo": reg_name, "files": files,
                    "rebuilt": False,
                    "usage_hint": (f"Re-attached existing index ({files} files) instantly. "
                                   "It's queryable now. Use refresh_repo to pick up code "
                                   "changes, or index_repo force=true to rebuild.")}

        # Auto-detect document-only directories (.docx/.pdf/.doc with no source code).
        # Seamlessly delegates to ingest_docs so UI/MCP index_repo calls work on doc folders.
        from ..docs_ingest.ingest import is_docs_only_dir
        if not force and is_docs_only_dir(repo):
            doc_res = ingest_docs(
                source_path=str(repo),
                repo_name=name,
                background=background,
            )
            if "error" not in doc_res:
                doc_res["started"] = True
                doc_res["docs_ingested"] = True
                if "index_job" in doc_res and isinstance(doc_res["index_job"], dict):
                    doc_res.update(doc_res["index_job"])
            return doc_res

        # No existing index (or an explicit rebuild) -> run a full index.
        if background:
            job = jobs.submit(repo, name, mode="full", reembed=reembed)
            return {"started": True, "background": True, **job.to_dict(),
                    "usage_hint": "Building index in background. Poll index_status for percent/ETA."}
        job = jobs.run_sync(repo, name, mode="full", reembed=reembed)
        return {"started": True, "background": False, **job.to_dict(),
                "usage_hint": "Repo is now queryable; try list_repos or search_code."}

    @mcp.tool
    @_guard
    def index_workspace(workspace_path: str, background: bool = True,
                        reindex_existing: bool = False) -> dict:
        """Discover every repo under a workspace and index them all.

        By default runs in the background (recommended for many/large repos) and
        skips repos that already have an index; poll progress with index_status.
        Set reindex_existing=true to re-index already-indexed repos.
        """
        root = Path(workspace_path).expanduser()
        if not root.is_dir():
            return {"error": f"not a directory: {workspace_path}"}
        cands = discovery.discover_repos(root)

        # Already-indexed repos: re-attach INSTANTLY (no rebuild) so they're queryable
        # right away — unless the caller explicitly asked to reindex them.
        attached = []
        for c in cands:
            if c.already_indexed and not reindex_existing:
                reg_name = registry.add_repo(c.root, c.root.name or str(c.root))
                attached.append(reg_name)

        targets = [c for c in cands if reindex_existing or not c.already_indexed]
        started = []
        for c in targets:
            name = c.root.name or str(c.root)
            if background:
                job = jobs.submit(c.root, name, mode="full")
            else:
                job = jobs.run_sync(c.root, name, mode="full")
            started.append(job.to_dict())

        return {
            "workspace": str(root.resolve()),
            "discovered": len(cands),
            "attached_existing": attached,
            "started": len(started),
            "background": background,
            "jobs": started,
            "usage_hint": ("Already-indexed repos are attached and queryable now. "
                           + ("New/changed repos are indexing — poll index_status."
                              if started else "Nothing new to build.")),
        }

    @mcp.tool
    @_guard
    def refresh_repo(path: str = None, repo: str = None, background: bool = False) -> dict:
        """Incrementally re-sync a repo's index (fast; only changed files).

        Identify the repo by `repo` name or `path`.
        """
        if repo:
            h = registry.resolve(repo)
            root = h.root
            name = h.name
        elif path:
            root = Path(path).expanduser().resolve()
            name = root.name or str(root)
        else:
            return {"error": "provide repo=<name> or path=<dir>"}
        if background:
            job = jobs.submit(root, name, mode="incremental")
            return {"started": True, "background": True, **job.to_dict()}
        job = jobs.run_sync(root, name, mode="incremental")
        return {"started": True, "background": False, **job.to_dict()}

    @mcp.tool
    @_guard
    def remove_repo(repo: str, keep_index: bool = False) -> dict:
        """Remove a repo and delete its on-disk index to reclaim storage (default).

        By default this deletes the repo's `.code-context` index directory, freeing
        the memory/disk it used. Pass keep_index=true to only unregister it from the
        server while leaving the index on disk. The source tree is never touched.
        """
        res = registry.remove_repo(repo, delete_index=not keep_index)
        res["remaining"] = registry.names()
        freed = res.get("freed_bytes")
        if res.get("index_deleted"):
            res["freed"] = _human_bytes(freed or 0)
            res["usage_hint"] = (f"Index deleted, freed {res['freed']}. "
                                 "Re-add later with index_repo. See list_repos.")
        else:
            res["usage_hint"] = ("Repo unregistered; index kept on disk. "
                                 "Re-add with index_repo (fast) or remove_repo again to delete it.")
        return res

    # ---- DB reference/rule ingestion (db_ingest) ----

    @mcp.tool
    @_guard
    def set_db_credentials(host: str = "localhost", port: int = 1521,
                           service: str = "ORCLPDB1", username: str = "",
                           password: str = "", sysdba: bool = False,
                           schema: str = "APP_SCHEMA", driver: str = "oracle",
                           test_now: bool = True) -> dict:
        """Save DB credentials for the reference-data ingester (local dev DBs only).

        Stored per-user at ~/.code-context/db-credentials.json (password base64-obfuscated).
        The ingester connects READ-ONLY and issues only SELECT against an allowlist of
        reference/lookup/business-rule tables. Do NOT point this at production.
        With test_now=true (default) the connection is verified immediately.
        """
        from ..db_ingest.credentials import DbCredentials, save_credentials, test_connection
        creds = DbCredentials(driver=driver, host=host, port=port, service=service,
                              username=username, password=password, sysdba=sysdba,
                              schema=schema)
        path = save_credentials(creds)
        out = {"saved": True, "path": str(path), "profile": creds.redacted(),
               "usage_hint": "Now call ingest_db to snapshot the reference tables and index them."}
        if test_now:
            out["connection"] = test_connection(creds)
            if not out["connection"].get("ok"):
                out["usage_hint"] = ("Credentials saved but the test connection failed — "
                                     "check host/port/service/user/password/sysdba.")
        return out

    @mcp.tool
    @_guard
    def ingest_db(out_dir: str = None, tables: list[str] = None,
                  lookup_row_cap: int = 0, background: bool = False) -> dict:
        """Snapshot allowlisted DB reference/rule tables to Markdown and index them.

        Uses the saved credentials (set_db_credentials). Snapshots an allowlist of
        reference/lookup/business-rule tables (action_step, action_step_decision,
        lookup, product_approval_matrix, scoring_*, ...) READ-ONLY, writes one .md per
        table (a heading per row, FK UUIDs resolved to names) into an isolated repo
        (default ~/.code-context/app-db), then indexes it so search_code/search_all
        can retrieve the actual rule/lookup values. Pass `tables` to restrict the set;
        `lookup_row_cap` to cap the large LOOKUP table (0 = whole table).
        """
        from ..db_ingest.ingest import default_out_dir, run_snapshot
        try:
            snap = run_snapshot(out_dir=out_dir, tables=tables,
                                lookup_row_cap=lookup_row_cap)
        except ValueError as exc:
            return {"error": str(exc),
                    "hint": "Call set_db_credentials first."}
        except Exception as exc:  # noqa: BLE001
            return {"error": f"snapshot failed: {exc}",
                    "hint": "Verify the saved DB credentials with set_db_credentials(test_now=true)."}

        repo_root = Path(snap.out_dir).resolve()
        name = repo_root.name or "app-db"
        # index the freshly-written markdown repo (full, since it's small)
        if background:
            job = jobs.submit(repo_root, name, mode="full")
        else:
            job = jobs.run_sync(repo_root, name, mode="full")
        return {
            "snapshot": {"out_dir": snap.out_dir, "total_rows": snap.total_rows,
                         "tables": snap.tables, "skipped": snap.skipped,
                         "errors": snap.errors},
            "index_job": job.to_dict(),
            "repo": name,
            "usage_hint": ("Reference data indexed as repo '%s'. Query it with "
                           "search_code/search_all (e.g. 'action step decision endpoint', "
                           "'approval matrix threshold'). Re-pull later with refresh_db." % name),
        }

    @mcp.tool
    @_guard
    def refresh_db(out_dir: str = None, tables: list[str] = None,
                   lookup_row_cap: int = 0) -> dict:
        """Re-snapshot the DB reference tables and re-index (pick up config changes)."""
        from ..db_ingest.ingest import run_snapshot
        try:
            snap = run_snapshot(out_dir=out_dir, tables=tables,
                                lookup_row_cap=lookup_row_cap)
        except ValueError as exc:
            return {"error": str(exc), "hint": "Call set_db_credentials first."}
        except Exception as exc:  # noqa: BLE001
            return {"error": f"snapshot failed: {exc}"}
        repo_root = Path(snap.out_dir).resolve()
        name = repo_root.name or "app-db"
        job = jobs.run_sync(repo_root, name, mode="incremental")
        return {"snapshot": {"out_dir": snap.out_dir, "total_rows": snap.total_rows,
                             "tables": snap.tables},
                "index_job": job.to_dict(), "repo": name,
                "usage_hint": "Reference data re-snapshotted and re-indexed."}

    # ---- Document ingestion (docs_ingest) ----

    @mcp.tool
    @_guard
    def ingest_docs(
        source_path: str,
        repo_name: str = None,
        target_dir: str = None,
        background: bool = False,
    ) -> dict:
        """Convert a folder of documents (.docx/.doc/.pdf/.md/.txt) to clean markdown and index them.

        Walks source_path recursively, converts Word documents and PDFs to clean
        markdown (preserving headings, lists, tables), copies existing markdown and
        text files, stages them into target_dir (default ~/.code-context/docs/<repo_name>),
        and registers + indexes it as an isolated code-context doc repo.
        """
        from ..docs_ingest.ingest import run_docs_ingest
        try:
            ingest_res = run_docs_ingest(
                src_dir=source_path,
                out_dir=target_dir,
                repo_name=repo_name,
            )
        except ValueError as exc:
            return {
                "error": str(exc),
                "hint": "Provide a valid source directory path containing documents.",
            }
        except Exception as exc:  # noqa: BLE001
            return {"error": f"doc ingestion failed: {exc}"}

        target = Path(ingest_res["target_dir"]).resolve()
        name = ingest_res["repo_name"]

        if background:
            job = jobs.submit(target, name, mode="full")
        else:
            job = jobs.run_sync(target, name, mode="full")

        return {
            "docs": {
                "source_path": ingest_res["source_path"],
                "target_dir": ingest_res["target_dir"],
                "total_written": ingest_res["total_written"],
                "stats": ingest_res["stats"],
                "errors": ingest_res["errors"],
            },
            "index_job": job.to_dict(),
            "repo": name,
            "usage_hint": (
                f"Documents converted and indexed as repo '{name}'. "
                f"Query it with search_code(repo='{name}', ...) or search_all. "
                + ("Index is building in background — poll index_status."
                   if background else "Queryable now.")
            ),
        }

    @mcp.tool
    @_guard
    def refresh_all(background: bool = False) -> dict:
        """Incrementally re-sync every registered repo (pick up latest code changes).

        Handy after pulling updates across a whole workspace. Only changed files are
        re-indexed per repo; unchanged repos return almost instantly.
        """
        handles = registry.indexed_handles()
        if not handles:
            return {"message": "no indexed repos to refresh", "refreshed": 0}
        outcomes = []
        for h in handles:
            if background:
                job = jobs.submit(h.root, h.name, mode="incremental")
                outcomes.append(job.to_dict())
            else:
                job = jobs.run_sync(h.root, h.name, mode="incremental")
                outcomes.append(job.to_dict())
        return {
            "refreshed": len(outcomes),
            "background": background,
            "jobs": outcomes,
            "usage_hint": ("Poll index_status to watch progress." if background
                           else "All repos synced to latest on-disk code."),
        }

    @mcp.tool
    @_guard
    def index_status(job_id: str = None) -> dict:
        """Check indexing job status. Omit job_id to list all jobs."""
        if job_id:
            job = jobs.get(job_id)
            if job is None:
                return {"error": f"no such job: {job_id}"}
            return job.to_dict()
        all_jobs = [j.to_dict() for j in jobs.all_jobs()]
        active = [j for j in all_jobs if j["status"] in ("queued", "running")]
        queryable = [j for j in all_jobs if j.get("queryable")]
        # one-line human summary per active job (percent + ETA)
        summary_lines = [j["summary"] for j in all_jobs if j["status"] in ("queued", "running")]
        overall = (" | ".join(summary_lines) if summary_lines
                   else ("all indexing complete" if all_jobs else "no indexing jobs yet"))
        return {"summary": overall, "jobs": all_jobs,
                "active": len(active), "queryable": len(queryable),
                "usage_hint": "Repos answer find_symbol / graph / lexical search as soon as "
                              "'queryable' is true; semantic search_code sharpens as the "
                              "'embedding' phase finishes (see percent / eta)."}

    @mcp.tool
    @_guard
    def find_symbol(name: str, kind: str | None = None, repo: str | None = None) -> dict:
        """Look up a symbol by name (identifier lookup). Optional kind + repo filter."""
        h = _pick(repo)
        res = symbols_tools.find_symbol(h.conn, name, kind)
        res["repo"] = h.name
        res["usage_hint"] = "Use file_outline then read_range to view a match's code."
        return res

    @mcp.tool
    @_guard
    def find_references(symbol_name: str, repo: str | None = None) -> dict:
        """Find where a symbol is used (incoming calls/references)."""
        h = _pick(repo)
        res = symbols_tools.find_references(h.conn, symbol_name)
        res["repo"] = h.name
        res["usage_hint"] = "Use callers_of for ranked callers, or read_range to inspect a site."
        return res

    @mcp.tool
    @_guard
    def callers_of(symbol_name: str, repo: str | None = None) -> dict:
        """Symbols that call the given symbol, ranked by centrality."""
        h = _pick(repo)
        res = gq.callers_of(h.conn, h.root, symbol_name)
        return {"repo": h.name, "symbol": symbol_name, "callers": res, "count": len(res),
                "usage_hint": "Use call_chain to trace a path, or impact_of_change for edit risk."}

    @mcp.tool
    @_guard
    def callees_of(symbol_name: str, repo: str | None = None) -> dict:
        """Symbols called by the given symbol, ranked by centrality."""
        h = _pick(repo)
        res = gq.callees_of(h.conn, h.root, symbol_name)
        return {"repo": h.name, "symbol": symbol_name, "callees": res, "count": len(res),
                "usage_hint": "Use read_range to inspect a callee's implementation."}

    @mcp.tool
    @_guard
    def call_chain(from_name: str, to_name: str, repo: str | None = None) -> dict:
        """Shortest call path between two symbols as ordered hops."""
        h = _pick(repo)
        hops = gq.call_chain(h.conn, h.root, from_name, to_name)
        return {"repo": h.name, "from": from_name, "to": to_name, "hops": hops,
                "found": bool(hops),
                "usage_hint": "Use read_range on each hop's file:line to read the code."}

    @mcp.tool
    @_guard
    def impact_of_change(symbol_name: str, repo: str | None = None) -> dict:
        """Symbols affected if the given symbol changes (depth-3 callers)."""
        h = _pick(repo)
        res = gq.impact_of_change(h.conn, h.root, symbol_name)
        return {"repo": h.name, "symbol": symbol_name, "affected": res, "count": len(res),
                "usage_hint": "Higher-pagerank affected symbols are the riskiest; inspect with read_range."}

    @mcp.tool(name="search_code")
    @_guard
    def search_code_tool(query: str, top_k: int | None = None, repo: str | None = None) -> dict:
        """Natural-language / hybrid code search (vector + lexical, fused + reranked).

        Pass repo="*" (or "all") to search across every indexed repo at once and get
        merged, repo-tagged results — useful for spanning a backend + frontend pair.
        """
        if repo in ("*", "all"):
            res = registry.search_all(query, top_k=top_k)
            res["usage_hint"] = ("Results span multiple repos (see each result's 'repo'). "
                                 "Use read_range with repo=<name> to fetch verified code.")
            return res
        h = _pick(repo)
        if h.is_empty():
            return {"error": f"repo '{h.name}' index is empty", "hint": "Run cc_index."}
        route = rt.route(h.conn, query)
        results = search_code(h.conn, registry.embedder, query, cfg=cfg, top_k=top_k)
        return {"repo": h.name, "query": query, "route": route, "results": results,
                "count": len(results),
                "usage_hint": "Use read_range on a result's path:line to get verified code. "
                              "Pass repo=\"*\" to search all repos at once."}

    @mcp.tool
    @_guard
    def search_all(query: str, top_k: int | None = None) -> dict:
        """Search across ALL indexed repos at once; merged, repo-tagged results.

        Ideal for cross-cutting questions over a backend + frontend (e.g. where a
        login endpoint defined in the backend is called from the frontend).
        """
        res = registry.search_all(query, top_k=top_k)
        res["usage_hint"] = ("Each result carries its 'repo'. Use read_range with "
                             "repo=<name> to open a match.")
        return res

    @mcp.tool
    @_guard
    def trace_http_bridge(endpoint: str | None = None, repo: str | None = None) -> dict:
        """Link frontend HTTP calls to backend routes across repos (cross-stack bridge).

        Harvests every HTTP route (Java @GetMapping/@PostMapping/@RequestMapping) and
        every HTTP client call (C# PostRequest/GetAsync, JS axios/fetch) and matches
        them by normalized verb+path. This stitches a multi-repo project (e.g. a C#
        frontend + Java backend) into one continuous graph so you can see which
        frontend method calls which backend controller.

        Pass endpoint=<substring> (e.g. "order-processing") to focus on one route/area.
        Pass repo=<name> to restrict to one repo (default: all indexed repos).
        Returns matched links (frontend↔backend) plus unmatched clients/servers.
        """
        res = registry.trace_http_bridge(endpoint=endpoint, repo=repo)
        c = res.get("counts", {})
        res["usage_hint"] = (
            f"{c.get('links', 0)} FE↔BE link(s). Use read_range on a link's "
            "frontend/backend file:line to inspect the call and handler. "
            "Unmatched clients often mean an interpolated URL or a route in an "
            "unindexed repo.")
        return res

    @mcp.tool
    @_guard
    def trace_full_flow(endpoint: str, max_depth: int = 6) -> dict:
        """Trace an endpoint end-to-end across the whole stack + emit a Mermaid diagram.

        Given an endpoint or handler substring (e.g. "order-processing"), this composes
        every enhancement into one flow:
            UI trigger (view element) -> frontend handler -> HTTP call -> backend
            controller -> downstream services / DB / integrations (following calls and
            dependency-injection edges).
        Returns, per matched flow: the ordered steps, a ready-to-render Mermaid
        sequenceDiagram, and the request/response DTOs (handler signatures) seen.

        Reads every indexed repo, so a frontend + backend pair traces as one continuous
        flow. This is the SRS/onboarding tool: one call replaces ~8 manual searches.
        """
        res = registry.trace_full_flow(endpoint, max_depth=max_depth)
        n = res.get("flow_count", 0)
        if n:
            res["usage_hint"] = (
                f"{n} flow(s) traced. Render each flow's 'mermaid' as a sequence "
                "diagram; 'steps' lists UI->FE->HTTP->BE->downstream; 'dtos' has the "
                "handler signatures. read_range a step's file:line for verified code.")
        else:
            res["usage_hint"] = (
                "No end-to-end link resolved for that endpoint. See unmatched_servers/"
                "unmatched_clients for partial hits, or try trace_http_bridge and a "
                "broader endpoint substring. The frontend or backend repo may be unindexed.")
        return res

    @mcp.tool
    @_guard
    def entity_graph(entity: str, repo: str | None = None, max_hops: int = 2) -> dict:
        """Trace a cross-domain Knowledge Graph connecting Docs, Code, and Database.

        Given a business concept, entity name, or database table (e.g. "loan", "kyc",
        "action_step", "trading"), this tool discovers and correlates entities across
        the three domains:
            1. Documentation (Word/PDF/Markdown specs and requirement sections)
            2. Code (UI views, HTTP routes, controllers, services, repositories)
            3. Database (tables, columns, foreign keys)
        Returns the interconnected nodes, relationship edges (specifies, calls, reads_writes),
        and a ready-to-render Mermaid diagram (flowchart LR).
        """
        res = registry.entity_graph(entity=entity, repo=repo, max_hops=max_hops)
        c = res.get("counts", {})
        res["usage_hint"] = (
            f"Knowledge Graph: {c.get('doc', 0)} doc section(s), {c.get('code', 0)} code symbol(s), "
            f"{c.get('database', 0)} DB table(s), and {c.get('edges', 0)} relationship edge(s). "
            "Render 'mermaid' in Markdown for visual graph representation."
        )
        return res

    @mcp.tool
    @_guard
    def file_outline(path: str, repo: str | None = None) -> dict:
        """List a file's symbols with line ranges (accepts a path suffix/basename)."""
        h = _pick(repo)
        resolved, err = _resolve_file(h, path)
        if err:
            return {"repo": h.name, **err}
        res = file_tools.file_outline(h.conn, resolved)
        res["repo"] = h.name
        res["usage_hint"] = "Use read_range with a symbol's line_start/line_end to read it."
        return res

    @mcp.tool
    @_guard
    def read_range(path: str, start: int, end: int, repo: str | None = None) -> dict:
        """Return exact source lines [start, end] (capped at 400; accepts path suffix)."""
        h = _pick(repo)
        resolved, err = _resolve_file(h, path)
        if err:
            return {"repo": h.name, **err}
        res = file_tools.read_range(h.root, resolved, start, end)
        res["repo"] = h.name
        res["usage_hint"] = "This is verified source. Prefer it over guessing code."
        return res

    @mcp.tool
    @_guard
    def repo_map(budget_tokens: int | None = None, repo: str | None = None) -> dict:
        """Token-budgeted repo tree (session start / broad questions)."""
        h = _pick(repo)
        budget = budget_tokens or cfg.repomap_budget_tokens
        tree = generate_repo_map(h.conn, budget_tokens=budget)
        return {"repo": h.name, "budget_tokens": budget, "tree": tree,
                "usage_hint": "Use find_symbol or search_code to drill into a file."}

    @mcp.tool
    @_guard
    def compare_refs(ref_a: str, ref_b: str, repo: str | None = None,
                     path_filter: str | None = None,
                     include_symbols: bool = True) -> dict:
        """Compare two git refs (branches/tags/commits) — e.g. 'uat' vs 'sit'.

        Local, no network: diffs refs already present on disk. Returns file-level
        changes (added/modified/deleted with +/- line counts) and, by default,
        symbol-level changes (which functions/classes/methods were added, removed, or
        had their signature modified). ref_a is the base, ref_b is compared against it
        (changes = what ref_b has relative to ref_a). Pass a submodule/relative path
        via `repo` (a registered repo name works too); use path_filter to scope.
        """
        from ..indexing.gitcompare import compare_refs as _cmp
        from ..indexing.symbol_diff import diff_symbols

        # resolve the repo root: a registered name, or treat `repo` as a path
        root = None
        if repo:
            try:
                root = registry.resolve(repo).root
            except RepoNotFoundError:
                p = Path(repo).expanduser()
                root = p if p.is_dir() else None
        else:
            try:
                root = registry.resolve(None).root
            except RepoNotFoundError:
                root = None
        if root is None:
            return {"error": f"could not resolve a repo for '{repo}'. Pass a repo "
                             "name (see list_repos) or an absolute path to the git repo."}

        res = _cmp(Path(root), ref_a, ref_b, path_filter=path_filter)
        if not res.ok:
            return {"error": res.error, "ref_a": ref_a, "ref_b": ref_b, "root": str(root)}

        payload = {
            "root": str(root),
            "ref_a": ref_a, "ref_b": ref_b,
            "summary": res.summary_counts(),
            "files": [
                {"path": f.path, "status": f.status,
                 "additions": f.additions, "deletions": f.deletions,
                 **({"old_path": f.old_path} if f.old_path else {})}
                for f in res.files
            ],
            "usage_hint": "Use read_range on a changed file, or search_code to explore.",
        }
        if include_symbols:
            sym = diff_symbols(Path(root), res)
            payload["symbol_changes"] = [
                {"path": s.path, "status": s.status,
                 "added": [{"symbol": c.qualified, "kind": c.kind} for c in s.added],
                 "removed": [{"symbol": c.qualified, "kind": c.kind} for c in s.removed],
                 "modified": [{"symbol": c.qualified, "kind": c.kind} for c in s.modified]}
                for s in sym
            ]
            payload["summary"]["files_with_symbol_changes"] = len(sym)
        return payload

    @mcp.tool
    @_guard
    def dependency_neighbors(path: str, repo: str | None = None) -> dict:
        """Files imported-by / importing the given file (accepts a path suffix/basename)."""
        h = _pick(repo)
        resolved, err = _resolve_file(h, path)
        if err:
            return {"repo": h.name, **err}
        res = gq.dependency_neighbors(h.conn, resolved)
        res["repo"] = h.name
        res["usage_hint"] = "Use file_outline on a neighbor to see its symbols."
        return res

    return mcp


def serve(repos: list[str] | None = None, config_path: str | None = None) -> None:
    registry = RepoRegistry.create(repos=repos, config_path=config_path)
    mcp = build_server(registry)
    mcp.run()  # stdio transport only (A.9)
