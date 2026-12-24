"""Evaluation harness (spec §13).

Runs golden queries against an indexed repo, routes each via the query router,
executes the matching tool(s), and measures:
  - recall@k: did a must_hit appear in the top-k results?
  - tool_calls per query (target <= 2)
  - approx tokens of returned context (logged only)

Usage:
  python eval/run_eval.py --repo <path> [--queries eval/queries.yaml]
                          [--top-k 8] [--min-recall 0.8]

If --repo is omitted, a temp copy of tests/fixtures/mini_repo is indexed.

Exit code is non-zero when recall@k < --min-recall (CI regression gate).
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from code_context.config import Config  # noqa: E402
from code_context.db import connection as db  # noqa: E402
from code_context.graph import queries as gq  # noqa: E402
from code_context.indexing import sync  # noqa: E402
from code_context.indexing.embedder import Embedder  # noqa: E402
from code_context.retrieval import router as rt  # noqa: E402
from code_context.retrieval.search import search_code  # noqa: E402

FIXTURE = _ROOT / "tests" / "fixtures" / "mini_repo"


def _approx_tokens(text: str) -> int:
    return max(0, len(text) // 4)


def _extract_graph_target(q: str) -> tuple[str, str] | None:
    """Parse a graph-intent query into (mode, symbol). Very small grammar."""
    low = q.lower()
    for prefix, mode in (("who calls", "callers"), ("callers of", "callers"),
                         ("callees of", "callees"), ("callees", "callees")):
        if low.startswith(prefix):
            sym = q[len(prefix):].strip()
            return mode, sym
    return None


def _result_ids(results: list[dict]) -> list[str]:
    """Flatten a result list into matchable identifiers (path, path:line, symbol)."""
    ids: list[str] = []
    for r in results:
        path = r.get("path")
        sym = r.get("symbol") or r.get("qualified_name")
        if path:
            ids.append(path)
            if r.get("line_start"):
                ids.append(f"{path}:{r['line_start']}")
        if sym:
            ids.append(sym)
    return ids


def _hit(must_hit: list[str], ids: list[str]) -> bool:
    idset = set(ids)
    return any(m in idset for m in must_hit)


def run_query(conn, embedder, cfg, item: dict, top_k: int) -> dict:
    q = item["q"]
    route = rt.route(conn, q)
    tool_calls = 1  # the router decision + one primary tool call
    ids: list[str] = []
    ctx_tokens = 0

    graph = _extract_graph_target(q)
    if graph is not None:
        mode, sym = graph
        if mode == "callers":
            res = gq.callers_of(conn, _REPO_ROOT, sym)
        else:
            res = gq.callees_of(conn, _REPO_ROOT, sym)
        ids = _result_ids(res)
        ctx_tokens = sum(_approx_tokens(str(r)) for r in res)
    elif route == rt.SYMBOLS:
        from code_context.tools.symbols_tools import find_symbol
        res = find_symbol(conn, q)
        ids = _result_ids(res["matches"])
        ctx_tokens = sum(_approx_tokens(str(m)) for m in res["matches"])
    else:
        results = search_code(conn, embedder, q, cfg=cfg, top_k=top_k)
        ids = _result_ids(results)
        ctx_tokens = sum(_approx_tokens(r.get("snippet", "")) for r in results)

    return {
        "q": q,
        "type": item.get("type"),
        "route": route,
        "hit": _hit(item["must_hit"], ids[: top_k * 3]),
        "tool_calls": tool_calls,
        "tokens": ctx_tokens,
        "must_hit": item["must_hit"],
        "got": ids[:top_k],
    }


_REPO_ROOT: Path = FIXTURE  # set in main()


def main() -> int:
    global _REPO_ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=None)
    ap.add_argument("--queries", default=str(Path(__file__).parent / "queries.yaml"))
    ap.add_argument("--top-k", type=int, default=8)
    ap.add_argument("--min-recall", type=float, default=0.0)
    ap.add_argument("--report", default=str(Path(__file__).parent / "last_report.md"))
    args = ap.parse_args()

    cfg = Config()

    if args.repo:
        repo = Path(args.repo).resolve()
        if not db.db_path_for_repo(repo).is_file():
            sync.full_index(cfg, repo)
    else:
        tmp = Path(tempfile.mkdtemp()) / "mini_repo"
        shutil.copytree(FIXTURE, tmp)
        sync.full_index(cfg, tmp)
        repo = tmp
    _REPO_ROOT = repo

    with open(args.queries, "r", encoding="utf-8") as fh:
        items = yaml.safe_load(fh)

    conn = db.connect(db.db_path_for_repo(repo), read_only=True, bootstrap=False)
    embedder = Embedder(cfg.embedder.model)

    rows = [run_query(conn, embedder, cfg, it, args.top_k) for it in items]
    hits = sum(1 for r in rows if r["hit"])
    recall = hits / len(rows) if rows else 0.0
    avg_calls = sum(r["tool_calls"] for r in rows) / len(rows) if rows else 0.0
    total_tokens = sum(r["tokens"] for r in rows)

    _write_report(args.report, repo, rows, recall, avg_calls, total_tokens, args.top_k)

    print(f"recall@{args.top_k}: {recall:.2%}  ({hits}/{len(rows)})")
    print(f"avg tool_calls/query: {avg_calls:.2f}   total tokens: {total_tokens}")
    failures = [r for r in rows if not r["hit"]]
    if failures:
        print("\nMISSES:")
        for r in failures:
            print(f"  [{r['route']}] {r['q']!r} -> expected {r['must_hit']}")
    print(f"\nreport: {args.report}")

    if recall < args.min_recall:
        print(f"\nFAIL: recall {recall:.2%} < min {args.min_recall:.2%}")
        return 1
    return 0


def _write_report(path, repo, rows, recall, avg_calls, total_tokens, top_k) -> None:
    lines = [
        "# code-context eval report",
        "",
        f"- repo: `{repo}`",
        f"- recall@{top_k}: **{recall:.2%}**",
        f"- avg tool_calls/query: {avg_calls:.2f}",
        f"- total tokens: {total_tokens}",
        "",
        "| hit | route | type | query | expected |",
        "|-----|-------|------|-------|----------|",
    ]
    for r in rows:
        mark = "✅" if r["hit"] else "❌"
        exp = ", ".join(r["must_hit"])
        lines.append(f"| {mark} | {r['route']} | {r['type']} | {r['q']} | {exp} |")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
