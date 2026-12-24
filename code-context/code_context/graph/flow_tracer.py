"""Full-flow tracer (F4): the payoff that composes F1 + F2 + F3.

Given an endpoint (or symbol) substring, assemble the end-to-end cross-stack flow:

    UI trigger (F3 ui_element)
      -> FE handler / call site (F3 handler edge + F1 client call)
      -> HTTP hop (F1 cross-repo bridge link)
      -> BE handler (F1 server route)
      -> downstream BE calls (F2 calls + DI-fanned edges): services, DB, integrations

and emit a Mermaid sequence diagram plus the DTOs (handler signatures) seen along the way.

Because repos have independent graphs (no persisted cross-repo edges), this works in two
layers, exactly as designed:
  * cross-repo HTTP correlation comes from graph.http_bridge.build_bridge
  * within-repo traversal (UI->handler upstream on FE, handler->downstream on BE) comes
    from graph.queries against each repo's own cached graph.

The tool is resilient: any leg that can't be resolved degrades to a note rather than
failing the whole trace.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import queries as gq
from .http_bridge import build_bridge, load_http_records


@dataclass
class RepoCtx:
    """One repo's handle essentials for tracing (name, root, connection)."""
    name: str
    root: object          # Path
    conn: object          # sqlite3.Connection


@dataclass
class FlowStep:
    actor: str            # participant label (from)
    target: str           # participant label (to)
    label: str            # arrow label
    kind: str             # 'ui' | 'http' | 'call'
    detail: dict = field(default_factory=dict)


def _sanitize(label: str) -> str:
    """Make a Mermaid-safe participant id/label (alnum + underscore)."""
    s = re.sub(r"[^0-9A-Za-z_]", "_", label or "unknown")
    return s[:48] or "unknown"


def _find_ui_triggers(ctx: RepoCtx, handler_symbol: str | None,
                      client_file: str | None) -> list[dict]:
    """UI elements (F3) that likely trigger the FE call.

    Two signals: (a) a ui_element in the SAME view file as the client call, and
    (b) a ui_element whose onclick/handler edge points at the FE handler symbol.
    """
    conn = ctx.conn
    out: list[dict] = []
    seen: set[int] = set()

    def _add(uid, name, file, line, via):
        if uid not in seen:
            seen.add(uid)
            out.append({"symbol": name, "file": file, "line": line, "via": via})

    # (b) ui_element -> handler call edge directly to the FE handler symbol
    if handler_symbol:
        for r in conn.execute(
            """
            SELECT s1.id AS uid, s1.name AS ui_name, f.path AS ui_file, s1.line_start
            FROM edges e
            JOIN symbols s1 ON s1.id = e.src_symbol_id
            JOIN symbols s2 ON s2.id = e.dst_symbol_id
            JOIN files f ON f.id = s1.file_id
            WHERE e.kind='calls' AND s1.kind='ui_element' AND s2.name=?
            """, (handler_symbol,)).fetchall():
            _add(r["uid"], r["ui_name"], r["ui_file"], r["line_start"], "handler")

    # (c) MULTI-HOP: walk BACKWARD from the FE handler symbol over `calls` edges (bounded)
    # to any enclosing method (e.g. an MVC controller action that calls the integration),
    # collecting ui_elements whose handler edge lands anywhere on that reverse frontier.
    # This closes the button -> js-fn -> ajax -> controller -> integration chain: the JS
    # fn reaches the controller action via the internal http bridge (a `calls`/handler
    # path), and the button's onclick edge points at the JS fn.
    if handler_symbol:
        frontier = _symbol_ids_named(conn, handler_symbol)
        walked: set[int] = set(frontier)
        for _ in range(6):  # depth bound
            if not frontier:
                break
            placeholders = ",".join("?" for _ in frontier)
            preds = conn.execute(
                f"SELECT DISTINCT e.src_symbol_id AS sid FROM edges e "
                f"WHERE e.kind='calls' AND e.dst_symbol_id IN ({placeholders}) "
                f"AND e.src_symbol_id IS NOT NULL", list(frontier)).fetchall()
            nxt = []
            for p in preds:
                sid = p["sid"]
                if sid in walked:
                    continue
                walked.add(sid)
                nxt.append(sid)
                # is this predecessor a ui_element? then it's a trigger
                meta = conn.execute(
                    "SELECT s.name, s.kind, f.path, s.line_start FROM symbols s "
                    "JOIN files f ON f.id=s.file_id WHERE s.id=?", (sid,)).fetchone()
                if meta and meta["kind"] == "ui_element":
                    _add(sid, meta["name"], meta["path"], meta["line_start"], "chain")
            # also: any ui_element whose handler edge targets a node on this frontier
            if nxt:
                ph2 = ",".join("?" for _ in nxt)
                for r in conn.execute(
                    f"SELECT s1.id AS uid, s1.name AS ui_name, f.path AS ui_file, s1.line_start "
                    f"FROM edges e JOIN symbols s1 ON s1.id=e.src_symbol_id "
                    f"JOIN files f ON f.id=s1.file_id "
                    f"WHERE e.kind='calls' AND s1.kind='ui_element' "
                    f"AND e.dst_symbol_id IN ({ph2})", nxt).fetchall():
                    _add(r["uid"], r["ui_name"], r["ui_file"], r["line_start"], "chain")
                # INTERNAL HTTP-BRIDGE HOP: if a node on this frontier is an MVC
                # controller action (a server route in this repo), bring in the JS
                # functions whose ajax client-call matches that route, and add them to
                # the frontier so the walk continues to their onclick ui_element.
                bridge_syms = _bridge_client_symbols_for_servers(conn, nxt)
                for sid in bridge_syms:
                    if sid not in walked:
                        walked.add(sid)
                        nxt.append(sid)
            frontier = nxt

    # (a) fallback: ui_element in the SAME view file as the client call site
    if client_file and not out:
        for r in conn.execute(
            """
            SELECT s.id AS uid, s.name AS ui_name, f.path AS ui_file, s.line_start
            FROM symbols s JOIN files f ON f.id = s.file_id
            WHERE s.kind='ui_element' AND f.path=?
            ORDER BY s.line_start
            """, (client_file,)).fetchall():
            _add(r["uid"], r["ui_name"], r["ui_file"], r["line_start"], "same-file")
    return out


def _symbol_ids_named(conn, name: str) -> list[int]:
    return [r["id"] for r in conn.execute(
        "SELECT id FROM symbols WHERE name=?", (name,)).fetchall()]


def _bridge_client_symbols_for_servers(conn, server_symbol_ids: list[int]) -> list[int]:
    """For symbols that are server HTTP routes (e.g. MVC controller actions), return the
    client-call symbols in the SAME repo whose ajax URL matches that route (verb-agnostic,
    normalized). This crosses the internal FE ajax -> MVC-controller hop that is a
    query-time bridge correlation, not a persisted graph edge."""
    if not server_symbol_ids:
        return []
    from .http_bridge import _action_name_match, _segments_match
    from ..indexing.http_routes import match_keys

    ph = ",".join("?" for _ in server_symbol_ids)
    servers = conn.execute(
        f"SELECT norm_path FROM http_endpoints WHERE role='server' AND symbol_id IN ({ph})",
        list(server_symbol_ids)).fetchall()
    if not servers:
        return []
    server_norms = [s["norm_path"] for s in servers]
    out: list[int] = []
    seen: set[int] = set()
    for c in conn.execute(
        "SELECT symbol_id, norm_path FROM http_endpoints WHERE role='client' "
        "AND symbol_id IS NOT NULL").fetchall():
        cn = c["norm_path"]
        for sn in server_norms:
            if (cn == sn or _segments_match(cn, sn) or (match_keys(cn) & match_keys(sn))
                    or _action_name_match(cn, sn)):
                if c["symbol_id"] not in seen:
                    seen.add(c["symbol_id"])
                    out.append(c["symbol_id"])
                break
    return out


def _dto_for_symbol(ctx: RepoCtx, symbol_name: str) -> dict | None:
    """Best-effort signature (DTO in/out) for a handler symbol."""
    r = ctx.conn.execute(
        "SELECT s.name, s.signature, f.path, s.line_start "
        "FROM symbols s JOIN files f ON f.id=s.file_id "
        "WHERE s.name=? AND s.signature IS NOT NULL AND s.signature != '' "
        "ORDER BY LENGTH(s.signature) DESC LIMIT 1",
        (symbol_name,),
    ).fetchone()
    if r is None:
        return None
    return {"symbol": r["name"], "signature": r["signature"],
            "file": r["path"], "line": r["line_start"]}


def trace_full_flow(endpoint: str, repos: list[RepoCtx],
                    max_depth: int = 6) -> dict:
    """Trace end-to-end flow(s) for an endpoint across the given repos.

    endpoint: substring of a route path or handler symbol (e.g. 'order-processing').
    repos: RepoCtx per indexed repo (name, root, conn).
    """
    # 1) cross-repo HTTP bridge, filtered to this endpoint
    records = []
    for ctx in repos:
        try:
            records.extend(load_http_records(ctx.conn, ctx.name))
        except Exception:  # noqa: BLE001
            continue
    bridge = build_bridge(records, endpoint=endpoint)
    links = bridge.get("links", [])

    ctx_by_name = {c.name: c for c in repos}
    flows: list[dict] = []
    dtos: list[dict] = []
    seen_dto_keys: set[tuple] = set()
    seen_link_keys: set[tuple] = set()

    def _add_dto(d: dict) -> None:
        k = (d.get("symbol"), d.get("file"), d.get("signature"))
        if k not in seen_dto_keys:
            seen_dto_keys.add(k)
            dtos.append(d)

    for link in links:
        fe = link["frontend"]
        be = link["backend"]
        key = (fe.get("repo"), fe.get("file"), fe.get("line"),
               be.get("repo"), be.get("symbol"))
        if key in seen_link_keys:
            continue
        seen_link_keys.add(key)

        steps: list[FlowStep] = []

        # --- FE upstream: UI trigger -> FE handler ---
        fe_ctx = ctx_by_name.get(fe.get("repo"))
        ui_triggers: list[dict] = []
        if fe_ctx is not None:
            ui_triggers = _find_ui_triggers(fe_ctx, fe.get("symbol"), fe.get("file"))
        fe_actor = fe.get("symbol") or (fe.get("file") or "frontend").split("/")[-1]
        if ui_triggers:
            trig = ui_triggers[0]
            steps.append(FlowStep(
                actor=_sanitize("UI_" + trig["symbol"]),
                target=_sanitize("FE_" + fe_actor),
                label="user action",
                kind="ui",
                detail={"ui": trig, "all_triggers": ui_triggers}))

        # --- HTTP hop: FE -> BE ---
        steps.append(FlowStep(
            actor=_sanitize("FE_" + fe_actor),
            target=_sanitize("BE_" + (be.get("symbol") or "handler")),
            label=f'{link["verb"]} {link["path"]}',
            kind="http",
            detail={"verb": link["verb"], "path": link["path"],
                    "frontend": fe, "backend": be}))

        # DTO for the BE handler
        be_ctx = ctx_by_name.get(be.get("repo"))
        if be_ctx is not None and be.get("symbol"):
            d = _dto_for_symbol(be_ctx, be["symbol"])
            if d:
                d["role"] = "request/response"
                _add_dto(d)

        # --- BE downstream: handler -> services/DB/integrations ---
        be_chain: list[dict] = []
        if be_ctx is not None and be.get("symbol"):
            be_chain = gq.downstream_calls(be_ctx.conn, be_ctx.root, be["symbol"],
                                           max_depth=max_depth)
            # build id->payload for from-linking
            by_id = {c["symbol_id"]: c for c in be_chain}
            prev_actor = _sanitize("BE_" + be["symbol"])
            for c in be_chain:
                if c["depth"] == 0:
                    continue
                frm = by_id.get(c["from_symbol_id"])
                frm_actor = _sanitize("BE_" + (frm["name"] if frm else be["symbol"]))
                steps.append(FlowStep(
                    actor=frm_actor,
                    target=_sanitize("BE_" + c["name"]),
                    label=c["name"],
                    kind="call",
                    detail={"symbol": c["name"], "path": c["path"],
                            "line": c["line_start"], "depth": c["depth"],
                            "kind": c["kind"]}))

        flows.append({
            "endpoint": {"verb": link["verb"], "path": link["path"]},
            "frontend": fe,
            "backend": be,
            "ui_triggers": ui_triggers,
            "backend_chain": be_chain,
            "steps": [_step_dict(s) for s in steps],
            "mermaid": _mermaid(steps),
        })

    result = {
        "endpoint": endpoint,
        "flows": flows,
        "flow_count": len(flows),
        "dtos": dtos,
        "repos_searched": [c.name for c in repos],
    }
    if not flows:
        # no FE↔BE link — still surface any server routes / client calls found so the
        # user sees a partial picture (e.g. backend-only, or an unmatched frontend call).
        result["unmatched_servers"] = bridge.get("unmatched_servers", [])
        result["unmatched_clients"] = bridge.get("unmatched_clients", [])
    return result


def _step_dict(s: FlowStep) -> dict:
    return {"from": s.actor, "to": s.target, "label": s.label,
            "kind": s.kind, "detail": s.detail}


def _mermaid(steps: list[FlowStep]) -> str:
    """Render a Mermaid sequenceDiagram from ordered steps."""
    if not steps:
        return "sequenceDiagram\n  note over system: no resolvable steps"
    # collect participants in first-seen order
    participants: list[str] = []
    seen: set[str] = set()
    for s in steps:
        for p in (s.actor, s.target):
            if p not in seen:
                seen.add(p)
                participants.append(p)
    lines = ["sequenceDiagram"]
    for p in participants:
        lines.append(f"  participant {p}")
    for s in steps:
        arrow = "->>" if s.kind in ("http", "ui") else "->>"
        label = s.label.replace(":", " ").replace("\n", " ")
        lines.append(f"  {s.actor}{arrow}{s.target}: {label}")
    return "\n".join(lines)
