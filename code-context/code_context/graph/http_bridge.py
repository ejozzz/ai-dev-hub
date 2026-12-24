"""Cross-stack HTTP bridge query (F1).

Links frontend HTTP client calls to backend route definitions by matching normalized
verb + path across ALL registered repos. This is the piece that turns a multi-repo
project (C# frontend + Java backend) into one continuous flow: a C#
PostRequest("/api/order-processing/trade/PF") is linked to the Java
@PostMapping("/trade/PF") on the controller whose class path is /api/order-processing.

Design: we do NOT persist cross-repo edges (repos have independent DBs). Instead we
read each repo's http_endpoints table and correlate at query time. Matching is
verb-aware and path-normalized, with a lenient /api-prefix fallback so a frontend that
prepends /api still matches a backend route mounted without it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from ..indexing.http_routes import match_keys


@dataclass
class HttpRecord:
    repo: str
    role: str          # 'server' | 'client'
    verb: str
    raw_path: str
    norm_path: str
    file: str
    line: int
    symbol: str | None
    symbol_id: int | None


@dataclass
class BridgeLink:
    verb: str
    path: str
    client: HttpRecord
    server: HttpRecord


def _has_http_table(conn: sqlite3.Connection) -> bool:
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='http_endpoints'"
        ).fetchone()
        return row is not None
    except sqlite3.Error:
        return False


def load_http_records(conn: sqlite3.Connection, repo_name: str) -> list[HttpRecord]:
    """Read a single repo's harvested HTTP routes/calls, resolving symbol + file names."""
    if not _has_http_table(conn):
        return []
    rows = conn.execute(
        """
        SELECT h.role, h.verb, h.raw_path, h.norm_path, h.line,
               f.path AS file_path, s.name AS symbol_name, h.symbol_id
        FROM http_endpoints h
        JOIN files f ON f.id = h.file_id
        LEFT JOIN symbols s ON s.id = h.symbol_id
        """
    ).fetchall()
    out: list[HttpRecord] = []
    for r in rows:
        out.append(HttpRecord(
            repo=repo_name, role=r["role"], verb=(r["verb"] or "ANY").upper(),
            raw_path=r["raw_path"], norm_path=r["norm_path"],
            file=r["file_path"], line=r["line"],
            symbol=r["symbol_name"], symbol_id=r["symbol_id"],
        ))
    return out


def _verbs_compatible(a: str, b: str) -> bool:
    return a == b or a == "ANY" or b == "ANY"


def _segments_match(client_norm: str, server_norm: str) -> bool:
    """Wildcard-aware path match — asymmetric + literal-anchored (avoids over-linking).

    The valid case we want to catch: the frontend hardcodes a value where the backend
    declares a path variable —
      client /enquiry/PF/*   (financingType baked in as the literal 'PF')
      server /enquiry/*/*    (@PathVariable financingType, orderId)   -> MATCH.

    Two guardrails prevent the over-matching that a naive wildcard match causes:
      1. ASYMMETRIC: only a SERVER '*' may absorb a client literal (a path variable
         accepts any value). A CLIENT '*' (a lost/interpolated value) may match ONLY a
         server '*' — never a server literal. Otherwise a mostly-wildcard client path
         like '/*/*/get' would match unrelated concrete routes.
      2. LITERAL ANCHOR: the two paths must agree on at least one shared non-wildcard
         segment. This stops '${host}/${token}/get' (-> '/*/*/get') from matching a
         order route it shares no real segment with, and stops one client fanning
         out to many backends.
    """
    c_parts = [p for p in client_norm.split("/") if p]
    s_parts = [p for p in server_norm.split("/") if p]
    if len(c_parts) != len(s_parts) or not s_parts:
        return False
    # exact string match is fine ONLY if it carries a literal anchor; two identical
    # all-wildcard paths ('/*/*' == '/*/*') share no real segment and must not link.
    if client_norm == server_norm:
        return any(p != "*" for p in s_parts)
    shared_literal = 0
    for cp, sp in zip(c_parts, s_parts):
        if cp == sp and cp != "*":
            shared_literal += 1
            continue
        if sp == "*":          # server param slot absorbs any client segment (incl. a literal)
            continue
        if cp == "*":          # client wildcard may ONLY line up with a server '*' (handled above)
            return False       # here sp is a literal -> reject
        return False           # two differing literals -> reject
    return shared_literal >= 1


def _action_name_match(client_norm: str, server_norm: str) -> bool:
    """Implicit-controller MVC action match: a SINGLE-segment client path (from an
    @Url.Action("X") with no controller arg) matches a server route whose LAST segment
    equals that action name. e.g. client '/SubmitOrder' <-> server '/Case/SubmitOrder'.

    Restricted to single-segment, non-wildcard client paths with >=2 server segments, so
    it can't collapse unrelated multi-segment paths. The action name must be a real
    literal (not '*') and reasonably specific (len>3) to avoid matching trivial verbs.
    """
    c_parts = [p for p in client_norm.split("/") if p]
    s_parts = [p for p in server_norm.split("/") if p]
    if len(c_parts) != 1 or len(s_parts) < 2:
        return False
    action = c_parts[0]
    if action == "*" or len(action) <= 3:
        return False
    return s_parts[-1] == action


def _prefix_of_wildcard_route(client_keys: set[str], server_norm: str) -> bool:
    """True if a client path is a server route with trailing wildcard segment(s) dropped.

    Handles the C# concat case: client "/x/y" vs server "/x/y/*" (the param was
    appended at runtime and never appears as a literal). Also matches the api-stripped
    variants via client_keys. Requires the dropped tail to be ALL wildcards, so we
    never link "/x/y" to an unrelated "/x/y/detail".
    """
    server_variants = match_keys(server_norm)
    for sk in server_variants:
        s_parts = [p for p in sk.split("/") if p]
        for ck in client_keys:
            c_parts = [p for p in ck.split("/") if p]
            if len(c_parts) >= len(s_parts):
                continue
            if s_parts[:len(c_parts)] != c_parts:
                continue
            tail = s_parts[len(c_parts):]
            if tail and all(t == "*" for t in tail):
                return True
    return False


def build_bridge(records: list[HttpRecord], endpoint: str | None = None) -> dict:
    """Correlate client calls to server routes across all provided records.

    endpoint (optional): filter to links whose path (or symbol) contains this substring
    (case-insensitive), so a caller can ask 'trace order-processing' and get just that.
    """
    servers = [r for r in records if r.role == "server"]
    clients = [r for r in records if r.role == "client"]

    # index servers by every match key (norm + api-stripped) + verb
    by_key: dict[tuple[str, str], list[HttpRecord]] = {}
    for s in servers:
        for key in match_keys(s.norm_path):
            by_key.setdefault((s.verb, key), []).append(s)

    links: list[BridgeLink] = []
    unmatched_clients: list[HttpRecord] = []

    for c in clients:
        matched: list[HttpRecord] = []
        seen_ids: set[int] = set()
        client_keys = match_keys(c.norm_path)
        # try exact verb first, then ANY on either side
        candidate_verbs = {c.verb, "ANY", "GET", "POST", "PUT", "DELETE", "PATCH"} \
            if c.verb == "ANY" else {c.verb, "ANY"}
        for ck in client_keys:
            for v in candidate_verbs:
                for s in by_key.get((v, ck), []):
                    if not _verbs_compatible(c.verb, s.verb):
                        continue
                    ident = id(s)
                    if ident in seen_ids:
                        continue
                    seen_ids.add(ident)
                    matched.append(s)
        # fallback: tolerate a lost trailing path param. Frontend clients that build
        # a URL by string concatenation (C# "/x/y/" + id) drop the param, leaving a
        # path that is a prefix of a server route whose remaining segments are all
        # wildcards (/x/y vs /x/y/*). Treat that as a match.
        if not matched:
            for s in servers:
                if not _verbs_compatible(c.verb, s.verb):
                    continue
                # (i) wildcard-aware segment match across ALL key variants: a server
                #     '*' (path variable) absorbs a hardcoded client literal, e.g.
                #     client /enquiry/PF/* <-> server /enquiry/*/*.
                seg_ok = any(
                    _segments_match(ck, sk)
                    for ck in client_keys
                    for sk in match_keys(s.norm_path)
                )
                # (ii) trailing wildcard dropped by C# string concat (client /x/y).
                # (iii) implicit-controller @Url.Action("X"): a single-segment client
                #       path /X matches a server route whose LAST segment is X (the MVC
                #       action name), e.g. client /SubmitOrder <-> server /Case/SubmitOrder.
                if seg_ok or _prefix_of_wildcard_route(client_keys, s.norm_path) \
                        or _action_name_match(c.norm_path, s.norm_path):
                    ident = id(s)
                    if ident not in seen_ids:
                        seen_ids.add(ident)
                        matched.append(s)
        if matched:
            for s in matched:
                links.append(BridgeLink(verb=c.verb if c.verb != "ANY" else s.verb,
                                        path=c.norm_path, client=c, server=s))
        else:
            unmatched_clients.append(c)

    # servers that no client calls (dead/ external endpoints) — useful signal
    linked_server_ids = {id(l.server) for l in links}
    unmatched_servers = [s for s in servers if id(s) not in linked_server_ids]

    if endpoint:
        needle = endpoint.lower().lstrip("/")
        def _match(rec: HttpRecord) -> bool:
            return (needle in (rec.norm_path or "").lower()
                    or needle in (rec.raw_path or "").lower()
                    or (rec.symbol and needle in rec.symbol.lower()))
        links = [l for l in links if _match(l.client) or _match(l.server)]
        unmatched_clients = [c for c in unmatched_clients if _match(c)]
        unmatched_servers = [s for s in unmatched_servers if _match(s)]

    return {
        "links": [_link_dict(l) for l in links],
        "unmatched_clients": [_rec_dict(c) for c in unmatched_clients],
        "unmatched_servers": [_rec_dict(s) for s in unmatched_servers],
        "counts": {
            "links": len(links),
            "servers": len(servers),
            "clients": len(clients),
            "unmatched_clients": len(unmatched_clients),
            "unmatched_servers": len(unmatched_servers),
        },
    }


def _rec_dict(r: HttpRecord) -> dict:
    return {
        "repo": r.repo, "verb": r.verb, "path": r.norm_path, "raw_path": r.raw_path,
        "file": r.file, "line": r.line, "symbol": r.symbol,
    }


def _link_dict(l: BridgeLink) -> dict:
    return {
        "verb": l.verb,
        "path": l.path,
        "frontend": {
            "repo": l.client.repo, "symbol": l.client.symbol,
            "file": l.client.file, "line": l.client.line, "raw_path": l.client.raw_path,
        },
        "backend": {
            "repo": l.server.repo, "symbol": l.server.symbol,
            "file": l.server.file, "line": l.server.line, "raw_path": l.server.raw_path,
        },
    }
